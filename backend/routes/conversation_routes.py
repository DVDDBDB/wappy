"""Conversation + message routes for the Inbox."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from auth import get_current_user
from db import get_db
from services import whatsapp_service
from services.contact_service import now_iso

router = APIRouter(prefix="/conversations", tags=["conversations"])


class SendMessageRequest(BaseModel):
    text: Optional[str] = Field(default=None, max_length=4096)
    template_name: Optional[str] = None
    template_language: Optional[str] = None


def _service_window_open(expires_at) -> bool:
    if not expires_at:
        return False
    if isinstance(expires_at, datetime):
        dt = expires_at
    else:
        try:
            dt = datetime.fromisoformat(str(expires_at))
        except ValueError:
            return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt > datetime.now(timezone.utc)


def _conv_public(conv: dict, contact: dict, preview: Optional[dict]) -> dict:
    return {
        "id": conv["_id"],
        "contact": {
            "id": contact["_id"],
            "name": contact.get("name") or contact.get("whatsapp_number", ""),
            "whatsapp_number": contact.get("whatsapp_number", ""),
            "profile_name": contact.get("profile_name"),
        },
        "last_message_at": conv.get("last_message_at"),
        "service_window_expires_at": conv.get("service_window_expires_at"),
        "service_window_open": _service_window_open(conv.get("service_window_expires_at")),
        "unread_count": conv.get("unread_count", 0),
        "last_message": (
            {
                "direction": preview.get("direction"),
                "text": (preview.get("text") or "")[:120],
                "type": preview.get("type"),
                "status": preview.get("status"),
            }
            if preview
            else None
        ),
    }


def _msg_public(m: dict) -> dict:
    return {
        "id": m["_id"],
        "direction": m.get("direction"),
        "type": m.get("type", "text"),
        "text": m.get("text", ""),
        "status": m.get("status"),
        "error_code": m.get("error_code"),
        "error_message": m.get("error_message"),
        "meta_message_id": m.get("meta_message_id"),
        "timestamp": m.get("timestamp") or m.get("created_at"),
    }


@router.get("")
async def list_conversations(
    search: Optional[str] = Query(default=None),
    user: dict = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    convs = await db.conversations.find(
        {"organization_id": org_id}
    ).sort("last_message_at", -1).to_list(length=500)

    contact_ids = [c["contact_id"] for c in convs]
    contacts = await db.contacts.find(
        {"organization_id": org_id, "_id": {"$in": contact_ids}}
    ).to_list(length=len(contact_ids) + 1)
    by_id = {c["_id"]: c for c in contacts}

    # last-message preview per conversation
    previews: dict[str, dict] = {}
    for cv in convs:
        m = await db.messages.find_one(
            {"organization_id": org_id, "conversation_id": cv["_id"]},
            sort=[("timestamp", -1), ("created_at", -1)],
        )
        if m:
            previews[cv["_id"]] = m

    result = []
    for cv in convs:
        contact = by_id.get(cv["contact_id"])
        if not contact:
            continue
        if search:
            s = search.lower().strip()
            hay = (contact.get("name") or "").lower() + " " + (contact.get("whatsapp_number") or "")
            if s not in hay:
                continue
        result.append(_conv_public(cv, contact, previews.get(cv["_id"])))
    return {"conversations": result}


@router.get("/{conversation_id}/messages")
async def list_messages(conversation_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]
    conv = await db.conversations.find_one(
        {"_id": conversation_id, "organization_id": org_id}
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    contact = await db.contacts.find_one(
        {"_id": conv["contact_id"], "organization_id": org_id}
    )
    msgs = await db.messages.find(
        {"organization_id": org_id, "conversation_id": conversation_id}
    ).sort([("timestamp", 1), ("created_at", 1)]).to_list(length=1000)
    return {
        "conversation": {
            "id": conv["_id"],
            "service_window_expires_at": conv.get("service_window_expires_at"),
            "service_window_open": _service_window_open(conv.get("service_window_expires_at")),
            "unread_count": conv.get("unread_count", 0),
            "contact": {
                "id": contact["_id"] if contact else None,
                "name": (contact or {}).get("name"),
                "whatsapp_number": (contact or {}).get("whatsapp_number"),
                "profile_name": (contact or {}).get("profile_name"),
            } if contact else None,
        },
        "messages": [_msg_public(m) for m in msgs],
    }


@router.post("/{conversation_id}/mark-read")
async def mark_read(conversation_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]
    res = await db.conversations.update_one(
        {"_id": conversation_id, "organization_id": org_id},
        {"$set": {"unread_count": 0}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"ok": True}


@router.post("/{conversation_id}/send")
async def send_message(
    conversation_id: str,
    payload: SendMessageRequest,
    user: dict = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    conv = await db.conversations.find_one(
        {"_id": conversation_id, "organization_id": org_id}
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    contact = await db.contacts.find_one(
        {"_id": conv["contact_id"], "organization_id": org_id}
    )
    if not contact:
        raise HTTPException(status_code=404, detail="Contact for conversation not found.")

    is_text = bool(payload.text and payload.text.strip())
    is_template = bool(payload.template_name)
    if not is_text and not is_template:
        raise HTTPException(status_code=400, detail="Provide either text or template_name.")

    # Server-side window enforcement for free-form text
    if is_text and not _service_window_open(conv.get("service_window_expires_at")):
        raise HTTPException(status_code=400, detail="The 24-hour service window has closed.")

    if is_template:
        tmpl = await db.whatsapp_templates.find_one({
            "organization_id": org_id,
            "name": payload.template_name,
            "language": payload.template_language,
        })
        if not tmpl:
            raise HTTPException(status_code=400, detail="Template not found. Sync templates first.")
        if tmpl.get("status") != "APPROVED":
            raise HTTPException(status_code=400, detail="Only APPROVED templates can be sent.")
        if tmpl.get("has_variables"):
            raise HTTPException(status_code=400, detail="Variable templates are not supported yet.")

    now = datetime.now(timezone.utc)
    now_iso_str = now.isoformat()
    msg_id = str(uuid.uuid4())
    base_msg = {
        "_id": msg_id,
        "organization_id": org_id,
        "conversation_id": conversation_id,
        "contact_id": contact["_id"],
        "direction": "outbound",
        "type": "template" if is_template else "text",
        "text": payload.text.strip() if is_text else f"[template: {payload.template_name}]",
        "created_at": now_iso_str,
        "timestamp": now_iso_str,
    }

    try:
        if is_template:
            result = await whatsapp_service.send_template_message(
                contact["whatsapp_number"], payload.template_name, payload.template_language
            )
        else:
            result = await whatsapp_service.send_text_message(
                contact["whatsapp_number"], payload.text.strip()
            )
        meta_id = None
        try:
            meta_id = (result.get("messages") or [{}])[0].get("id")
        except Exception:
            pass
        base_msg["meta_message_id"] = meta_id
        base_msg["status"] = "sent"
        try:
            await db.messages.insert_one(base_msg)
        except Exception:
            # Extremely unlikely duplicate meta_message_id — fall back to stub without meta id
            base_msg.pop("meta_message_id", None)
            await db.messages.insert_one(base_msg)
        await db.conversations.update_one(
            {"_id": conversation_id},
            {"$set": {"last_message_at": now_iso_str}},
        )
        return {"ok": True, "message": _msg_public(base_msg)}
    except whatsapp_service.WhatsAppServiceError as e:
        base_msg["status"] = "failed"
        base_msg["error_message"] = e.message
        await db.messages.insert_one(base_msg)
        await db.conversations.update_one(
            {"_id": conversation_id},
            {"$set": {"last_message_at": now_iso_str}},
        )
        return {"ok": False, "message": e.message, "recorded_message": _msg_public(base_msg)}
