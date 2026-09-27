"""Campaign routes — create draft, send, list, detail."""
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user
from db import get_db
from services import whatsapp_service
from services.campaign_service import (
    CampaignValidationError,
    validate_campaign,
)

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    template_name: str
    template_language: str
    contact_ids: list[str] = Field(min_length=1, max_length=10)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _audit(db, user: dict, event: str, meta: dict) -> None:
    await db.audit_logs.insert_one({
        "_id": str(uuid.uuid4()),
        "organization_id": user["organization_id"],
        "user_id": user["_id"],
        "event": event,
        "meta": meta,
        "created_at": _now_iso(),
    })


async def _campaign_counts(db, campaign_id: str) -> dict:
    """Aggregate campaign_recipients statuses into count buckets."""
    pipeline = [
        {"$match": {"campaign_id": campaign_id}},
        {"$group": {"_id": "$status", "n": {"$sum": 1}}},
    ]
    counts = {"pending": 0, "sent": 0, "delivered": 0, "read": 0, "failed": 0, "total": 0}
    async for row in db.campaign_recipients.aggregate(pipeline):
        st = row["_id"] or "pending"
        counts[st] = row["n"]
        counts["total"] += row["n"]
    return counts


def _derive_status(counts: dict, was_sent: bool) -> str:
    if not was_sent:
        return "draft"
    if counts.get("failed", 0) > 0:
        return "completed_with_failures"
    return "sent"


def _public_campaign(doc: dict, counts: dict) -> dict:
    return {
        "id": doc["_id"],
        "name": doc.get("name"),
        "template_name": doc.get("template_name"),
        "template_language": doc.get("template_language"),
        "status": _derive_status(counts, bool(doc.get("sent_at"))),
        "created_at": doc.get("created_at"),
        "sent_at": doc.get("sent_at"),
        "counts": counts,
    }


@router.get("")
async def list_campaigns(user: dict = Depends(get_current_user)):
    db = get_db()
    docs = await db.campaigns.find(
        {"organization_id": user["organization_id"]}
    ).sort("created_at", -1).to_list(length=200)
    out = []
    for d in docs:
        counts = await _campaign_counts(db, d["_id"])
        out.append(_public_campaign(d, counts))
    return {"campaigns": out}


@router.post("")
async def create_campaign(payload: CampaignCreate, user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]
    try:
        validated = await validate_campaign(
            db, org_id, payload.contact_ids, payload.template_name, payload.template_language
        )
    except CampaignValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))

    tmpl = validated["template"]
    if tmpl.get("has_variables"):
        raise HTTPException(status_code=400, detail="Variable templates are not supported in this MVP.")

    campaign_id = str(uuid.uuid4())
    doc = {
        "_id": campaign_id,
        "organization_id": org_id,
        "name": payload.name.strip(),
        "template_name": payload.template_name,
        "template_language": payload.template_language,
        "created_by": user["_id"],
        "created_at": _now_iso(),
        "sent_at": None,
    }
    await db.campaigns.insert_one(doc)
    now = _now_iso()
    recipient_docs = [
        {
            "_id": str(uuid.uuid4()),
            "organization_id": org_id,
            "campaign_id": campaign_id,
            "contact_id": c["_id"],
            "status": "pending",
            "created_at": now,
        }
        for c in validated["contacts"]
    ]
    if recipient_docs:
        await db.campaign_recipients.insert_many(recipient_docs)
    await _audit(db, user, "campaign.created", {"campaign_id": campaign_id, "recipients": len(recipient_docs)})
    counts = await _campaign_counts(db, campaign_id)
    return {"campaign": _public_campaign(doc, counts)}


async def _recipients_view(db, campaign_id: str) -> list[dict]:
    rec_docs = await db.campaign_recipients.find(
        {"campaign_id": campaign_id}
    ).to_list(length=1000)
    contact_ids = [r["contact_id"] for r in rec_docs]
    contacts = await db.contacts.find({"_id": {"$in": contact_ids}}).to_list(length=len(contact_ids) + 1)
    by_id = {c["_id"]: c for c in contacts}
    out = []
    for r in rec_docs:
        c = by_id.get(r["contact_id"]) or {}
        out.append({
            "id": r["_id"],
            "contact_id": r["contact_id"],
            "name": c.get("name") or c.get("whatsapp_number", ""),
            "whatsapp_number": c.get("whatsapp_number", ""),
            "status": r.get("status", "pending"),
            "error_message": r.get("error_message"),
            "meta_message_id": r.get("meta_message_id"),
            "sent_at": r.get("sent_at"),
            "updated_at": r.get("updated_at"),
        })
    return out


@router.get("/{campaign_id}")
async def get_campaign(campaign_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    doc = await db.campaigns.find_one(
        {"_id": campaign_id, "organization_id": user["organization_id"]}
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    counts = await _campaign_counts(db, campaign_id)
    return {
        "campaign": _public_campaign(doc, counts),
        "recipients": await _recipients_view(db, campaign_id),
    }


@router.post("/{campaign_id}/send")
async def send_campaign(campaign_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]
    doc = await db.campaigns.find_one({"_id": campaign_id, "organization_id": org_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    if doc.get("sent_at"):
        raise HTTPException(status_code=400, detail="Campaign has already been sent.")

    recipients = await db.campaign_recipients.find(
        {"campaign_id": campaign_id}
    ).to_list(length=100)
    if len(recipients) == 0:
        raise HTTPException(status_code=400, detail="Campaign has no recipients.")
    if len(recipients) > 10:
        raise HTTPException(status_code=400, detail="Campaigns are limited to 10 recipients.")

    # Confirm the template is still approved + variable-free right before send
    tmpl = await db.whatsapp_templates.find_one({
        "organization_id": org_id,
        "name": doc["template_name"],
        "language": doc["template_language"],
    })
    if not tmpl:
        raise HTTPException(status_code=400, detail="Template not found — re-sync templates.")
    if tmpl.get("status") != "APPROVED":
        raise HTTPException(status_code=400, detail="Template is no longer APPROVED.")
    if tmpl.get("has_variables"):
        raise HTTPException(status_code=400, detail="Variable templates are not supported.")

    contact_ids = [r["contact_id"] for r in recipients]
    contacts = await db.contacts.find({"_id": {"$in": contact_ids}}).to_list(length=len(contact_ids) + 1)
    by_id = {c["_id"]: c for c in contacts}

    for r in recipients:
        contact = by_id.get(r["contact_id"])
        if not contact or contact.get("opt_in_status") != "active":
            await db.campaign_recipients.update_one(
                {"_id": r["_id"]},
                {"$set": {
                    "status": "failed",
                    "error_message": "Recipient is not opted in.",
                    "updated_at": _now_iso(),
                }},
            )
            continue
        try:
            result = await whatsapp_service.send_template_message(
                contact["whatsapp_number"], doc["template_name"], doc["template_language"]
            )
            meta_id = None
            try:
                meta_id = (result.get("messages") or [{}])[0].get("id")
            except Exception:
                pass
            update = {
                "status": "sent",
                "meta_message_id": meta_id,
                "sent_at": _now_iso(),
                "updated_at": _now_iso(),
                "error_message": None,
            }
            await db.campaign_recipients.update_one({"_id": r["_id"]}, {"$set": update})
            # Also record an outbound message for the recipient's conversation, if any
            conv = await db.conversations.find_one({
                "organization_id": org_id,
                "contact_id": contact["_id"],
            })
            if conv:
                await db.messages.insert_one({
                    "_id": str(uuid.uuid4()),
                    "organization_id": org_id,
                    "conversation_id": conv["_id"],
                    "contact_id": contact["_id"],
                    "direction": "outbound",
                    "type": "template",
                    "text": f"[template: {doc['template_name']}]",
                    "meta_message_id": meta_id,
                    "status": "sent",
                    "timestamp": _now_iso(),
                    "created_at": _now_iso(),
                    "campaign_id": campaign_id,
                })
        except whatsapp_service.WhatsAppServiceError as e:
            await db.campaign_recipients.update_one(
                {"_id": r["_id"]},
                {"$set": {
                    "status": "failed",
                    "error_message": e.message,
                    "sent_at": _now_iso(),
                    "updated_at": _now_iso(),
                }},
            )

    await db.campaigns.update_one(
        {"_id": campaign_id}, {"$set": {"sent_at": _now_iso()}}
    )
    await _audit(db, user, "campaign.sent", {"campaign_id": campaign_id})
    counts = await _campaign_counts(db, campaign_id)
    doc = await db.campaigns.find_one({"_id": campaign_id})
    return {
        "campaign": _public_campaign(doc, counts),
        "recipients": await _recipients_view(db, campaign_id),
    }
