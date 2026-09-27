"""Settings → WhatsApp connection page endpoints (authenticated)."""
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from auth import get_current_user
from db import get_db
from models import SendTestMessageRequest
from services import whatsapp_service
from services.stubs import FEATURE_FLAGS

logger = logging.getLogger("settings")
router = APIRouter(prefix="/settings", tags=["settings"])


def _webhook_url(request: Request) -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/api/whatsapp/webhook"


def _safe_env(name: str) -> str:
    """Return a non-secret env value (may be empty)."""
    return os.environ.get(name, "") or ""


@router.get("/whatsapp/status")
async def whatsapp_status(request: Request, user: dict = Depends(get_current_user)):
    db = get_db()
    org = await db.organizations.find_one({"_id": user["organization_id"]}) or {}
    configured = whatsapp_service.credentials_present()
    status = "connected" if configured else "not_configured"
    return {
        "status": status,
        "phone_number_id": _safe_env("WHATSAPP_PHONE_NUMBER_ID"),
        "business_account_id": _safe_env("WHATSAPP_BUSINESS_ACCOUNT_ID"),
        "graph_api_version": _safe_env("META_GRAPH_API_VERSION") or "v23.0",
        "webhook_url": _webhook_url(request),
        "verify_token_configured": bool(_safe_env("WHATSAPP_VERIFY_TOKEN")),
        "app_secret_configured": bool(_safe_env("META_APP_SECRET")),
        "last_successful_connection_at": org.get("last_successful_connection_at"),
        "last_webhook_received_at": org.get("last_webhook_received_at"),
        "message": None if configured else "WhatsApp credentials are not configured. Add them to the server environment.",
    }


async def _record_audit(db, user: dict, event: str, meta: dict[str, Any] | None = None) -> None:
    await db.audit_logs.insert_one({
        "_id": str(uuid.uuid4()),
        "organization_id": user["organization_id"],
        "user_id": user["_id"],
        "event": event,
        "meta": meta or {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    })


@router.post("/whatsapp/test-connection")
async def test_connection(user: dict = Depends(get_current_user)):
    db = get_db()
    if not whatsapp_service.credentials_present():
        await _record_audit(db, user, "whatsapp.test_connection.skipped")
        return {
            "ok": False,
            "status": "not_configured",
            "message": "WhatsApp credentials are not configured. Add them to the server environment.",
        }
    try:
        info = await whatsapp_service.test_connection()
    except whatsapp_service.WhatsAppServiceError as e:
        await _record_audit(db, user, "whatsapp.test_connection.failed", {"error": e.message})
        return {"ok": False, "status": "error", "message": e.message}

    now_iso = datetime.now(timezone.utc).isoformat()
    await db.organizations.update_one(
        {"_id": user["organization_id"]},
        {"$set": {"last_successful_connection_at": now_iso}},
    )
    await _record_audit(db, user, "whatsapp.test_connection.success")
    return {
        "ok": True,
        "status": "connected",
        "message": f"Connected to {info.get('display_phone_number', 'WhatsApp')}",
        "display_phone_number": info.get("display_phone_number"),
        "verified_name": info.get("verified_name"),
        "quality_rating": info.get("quality_rating"),
        "last_successful_connection_at": now_iso,
    }


@router.post("/whatsapp/send-test-message")
async def send_test_message(
    body: SendTestMessageRequest, user: dict = Depends(get_current_user)
):
    db = get_db()
    if not whatsapp_service.credentials_present():
        return {
            "ok": False,
            "message": "WhatsApp credentials are not configured. Add them to the server environment.",
        }
    to = whatsapp_service.normalize_phone_number(body.recipient)
    if not to:
        raise HTTPException(status_code=400, detail="Recipient phone number is invalid.")

    try:
        if body.message_type == "template":
            if not body.template_name or not body.template_language:
                raise HTTPException(status_code=400, detail="Template name and language are required.")
            tmpl = await db.whatsapp_templates.find_one({
                "organization_id": user["organization_id"],
                "name": body.template_name,
                "language": body.template_language,
            })
            if not tmpl:
                raise HTTPException(status_code=400, detail="Template not found. Sync templates first.")
            if tmpl.get("status") != "APPROVED":
                raise HTTPException(status_code=400, detail="Only APPROVED templates can be sent.")
            if tmpl.get("has_variables"):
                raise HTTPException(status_code=400, detail="Variable templates are not supported in the test send yet.")
            result = await whatsapp_service.send_template_message(to, body.template_name, body.template_language)
            await _record_audit(db, user, "whatsapp.test_send.template", {"template": body.template_name})
        else:
            if not body.text or not body.text.strip():
                raise HTTPException(status_code=400, detail="Message text is required.")
            result = await whatsapp_service.send_text_message(to, body.text.strip())
            await _record_audit(db, user, "whatsapp.test_send.text")
    except whatsapp_service.WhatsAppServiceError as e:
        await _record_audit(db, user, "whatsapp.test_send.failed", {"error": e.message})
        return {"ok": False, "message": e.message}
    meta_id = None
    try:
        meta_id = (result.get("messages") or [{}])[0].get("id")
    except Exception:
        pass
    return {"ok": True, "message_id": meta_id, "message": "Message queued to WhatsApp."}


@router.post("/whatsapp/sync-templates")
async def sync_templates(user: dict = Depends(get_current_user)):
    db = get_db()
    if not whatsapp_service.credentials_present():
        return {
            "ok": False,
            "message": "WhatsApp credentials are not configured. Add them to the server environment.",
            "synced": 0,
        }
    try:
        templates = await whatsapp_service.fetch_templates()
    except whatsapp_service.WhatsAppServiceError as e:
        return {"ok": False, "message": e.message, "synced": 0}

    now_iso = datetime.now(timezone.utc).isoformat()
    count = 0
    for t in templates:
        name = t.get("name")
        language = t.get("language")
        if not name or not language:
            continue
        has_vars = whatsapp_service.template_has_variables(t.get("components"))
        doc = {
            "organization_id": user["organization_id"],
            "name": name,
            "language": language,
            "status": t.get("status"),
            "category": t.get("category"),
            "components": t.get("components"),
            "has_variables": has_vars,
            "updated_at": now_iso,
        }
        await db.whatsapp_templates.update_one(
            {"organization_id": user["organization_id"], "name": name, "language": language},
            {"$set": doc, "$setOnInsert": {"_id": str(uuid.uuid4()), "created_at": now_iso}},
            upsert=True,
        )
        count += 1

    await db.organizations.update_one(
        {"_id": user["organization_id"]},
        {"$set": {"last_templates_synced_at": now_iso}},
    )
    await _record_audit(db, user, "whatsapp.templates.synced", {"count": count})
    return {"ok": True, "synced": count, "last_synced_at": now_iso}


@router.get("/whatsapp/templates")
async def list_templates(user: dict = Depends(get_current_user)):
    db = get_db()
    docs = await db.whatsapp_templates.find(
        {"organization_id": user["organization_id"]}
    ).sort("name", 1).to_list(length=500)
    out = []
    for d in docs:
        out.append({
            "name": d.get("name"),
            "language": d.get("language"),
            "status": d.get("status"),
            "category": d.get("category"),
            "has_variables": d.get("has_variables", False),
        })
    org = await db.organizations.find_one({"_id": user["organization_id"]}) or {}
    return {"templates": out, "last_synced_at": org.get("last_templates_synced_at")}


@router.get("/feature-flags")
async def feature_flags(user: dict = Depends(get_current_user)):
    return {"flags": FEATURE_FLAGS}


@router.post("/demo-data/remove")
async def remove_demo_data(user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]
    contacts = await db.contacts.find(
        {"organization_id": org_id, "is_demo": True}
    ).to_list(length=100)
    contact_ids = [c["_id"] for c in contacts]
    conv_docs = await db.conversations.find(
        {"organization_id": org_id, "contact_id": {"$in": contact_ids}}
    ).to_list(length=200)
    conv_ids = [c["_id"] for c in conv_docs]

    msg_res = await db.messages.delete_many(
        {"organization_id": org_id, "conversation_id": {"$in": conv_ids}}
    )
    conv_res = await db.conversations.delete_many(
        {"organization_id": org_id, "contact_id": {"$in": contact_ids}}
    )
    contact_res = await db.contacts.delete_many(
        {"organization_id": org_id, "is_demo": True}
    )
    await _record_audit(db, user, "demo_data.removed", {
        "contacts": contact_res.deleted_count,
        "conversations": conv_res.deleted_count,
        "messages": msg_res.deleted_count,
    })
    return {
        "ok": True,
        "removed": {
            "contacts": contact_res.deleted_count,
            "conversations": conv_res.deleted_count,
            "messages": msg_res.deleted_count,
        },
    }
