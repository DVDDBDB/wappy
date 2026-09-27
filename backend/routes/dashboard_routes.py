"""Dashboard metrics — 8 numbers + recent 5 conversations."""
import os

from fastapi import APIRouter, Depends

from auth import get_current_user
from db import get_db
from services import whatsapp_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/metrics")
async def metrics(user: dict = Depends(get_current_user)):
    db = get_db()
    org_id = user["organization_id"]

    configured = whatsapp_service.credentials_present()
    connection_status = "connected" if configured else "not_configured"

    total_contacts = await db.contacts.count_documents({"organization_id": org_id})
    total_conversations = await db.conversations.count_documents({"organization_id": org_id})

    # Message status counts (outbound only for delivery health)
    async def _n(status: str) -> int:
        return await db.messages.count_documents({
            "organization_id": org_id,
            "direction": "outbound",
            "status": status,
        })

    sent = await _n("sent")
    delivered = await _n("delivered")
    read = await _n("read")
    failed = await _n("failed")

    convs = await db.conversations.find(
        {"organization_id": org_id}
    ).sort("last_message_at", -1).to_list(length=5)
    contact_ids = [c["contact_id"] for c in convs]
    contacts = await db.contacts.find(
        {"organization_id": org_id, "_id": {"$in": contact_ids}}
    ).to_list(length=len(contact_ids) + 1)
    by_id = {c["_id"]: c for c in contacts}

    recent = []
    for cv in convs:
        contact = by_id.get(cv["contact_id"]) or {}
        last_msg = await db.messages.find_one(
            {"organization_id": org_id, "conversation_id": cv["_id"]},
            sort=[("timestamp", -1), ("created_at", -1)],
        )
        recent.append({
            "conversation_id": cv["_id"],
            "contact_name": contact.get("name") or contact.get("whatsapp_number", ""),
            "whatsapp_number": contact.get("whatsapp_number"),
            "preview": ((last_msg or {}).get("text") or "")[:120],
            "last_message_at": cv.get("last_message_at"),
            "unread_count": cv.get("unread_count", 0),
        })

    return {
        "connection_status": connection_status,
        "totals": {
            "contacts": total_contacts,
            "conversations": total_conversations,
            "sent": sent,
            "delivered": delivered,
            "read": read,
            "failed": failed,
        },
        "recent_conversations": recent,
    }
