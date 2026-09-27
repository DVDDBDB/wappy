"""Meta WhatsApp webhook endpoints (public, no auth)."""
import hmac
import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from db import get_db
from services import whatsapp_service

logger = logging.getLogger("webhook")
router = APIRouter(prefix="/whatsapp", tags=["whatsapp-webhook"])


@router.get("/webhook")
async def verify_webhook(request: Request):
    """Meta subscription verification handshake."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token") or ""
    challenge = params.get("hub.challenge") or ""
    expected = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
    if mode != "subscribe" or not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Verification failed")
    return PlainTextResponse(content=challenge, status_code=200)


async def _organization_id(db) -> str | None:
    org = await db.organizations.find_one({})
    return org["_id"] if org else None


@router.post("/webhook")
async def receive_webhook(request: Request):
    """Signed webhook receiver. Verify -> process -> ack."""
    if not os.environ.get("META_APP_SECRET"):
        raise HTTPException(
            status_code=503,
            detail="Webhook receiver is not configured (META_APP_SECRET missing).",
        )
    raw = await request.body()
    sig = request.headers.get("X-Hub-Signature-256") or request.headers.get("x-hub-signature-256")
    if not whatsapp_service.verify_webhook_signature(raw, sig):
        raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    db = get_db()
    org_id = await _organization_id(db)
    now_iso = datetime.now(timezone.utc).isoformat()

    await db.webhook_events.insert_one({
        "_id": str(uuid.uuid4()),
        "organization_id": org_id,
        "payload": payload,
        "received_at": now_iso,
    })

    # Update last-webhook-received timestamp on the org
    if org_id:
        await db.organizations.update_one(
            {"_id": org_id}, {"$set": {"last_webhook_received_at": now_iso}}
        )

    if not org_id:
        # No org yet — still ack so Meta doesn't retry forever
        return {"ok": True, "note": "no organization configured"}

    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            if value.get("messages"):
                try:
                    await whatsapp_service.process_incoming_message(db, org_id, value)
                except Exception as e:
                    logger.exception("process_incoming_message failed: %s", e)
            if value.get("statuses"):
                try:
                    await whatsapp_service.process_status_update(db, org_id, value)
                except Exception as e:
                    logger.exception("process_status_update failed: %s", e)

    return {"ok": True}
