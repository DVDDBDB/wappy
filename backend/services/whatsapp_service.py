"""WhatsApp Cloud API service. Real Meta calls only — no mocked responses."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

logger = logging.getLogger("whatsapp")

# Friendly Meta error mapping. Codes per WhatsApp Cloud API docs.
FRIENDLY_ERRORS = {
    190: "WhatsApp access token is invalid or expired. Update it in server env.",
    100: "WhatsApp Phone Number ID or WABA ID is incorrect.",
    10: "Permission denied — this token cannot access the requested resource.",
    131026: "Recipient is not permitted (test accounts require adding the number as a tester).",
    131030: "Recipient phone number is not allowed for this test environment.",
    131047: "The 24-hour customer service window is closed — send an approved template instead.",
    131051: "This message type is not supported.",
    132000: "This template is not approved yet.",
    132001: "Template not found. Sync templates from the WhatsApp Business Manager.",
    132005: "Template parameter count mismatch.",
    130429: "Rate limit hit — try again in a moment.",
    80007: "Rate limit hit — try again in a moment.",
    131056: "Business account restrictions prevent this send.",
}


def normalize_phone_number(raw: str) -> str:
    """Return digits-only international format (strip +, spaces, dashes, parens)."""
    return re.sub(r"\D+", "", raw or "")


def _env(key: str) -> str:
    return os.environ.get(key, "").strip()


def credentials_present() -> bool:
    return bool(
        _env("WHATSAPP_ACCESS_TOKEN")
        and _env("WHATSAPP_PHONE_NUMBER_ID")
        and _env("WHATSAPP_BUSINESS_ACCOUNT_ID")
    )


def _graph_version() -> str:
    return _env("META_GRAPH_API_VERSION") or "v23.0"


def _base_url() -> str:
    return f"https://graph.facebook.com/{_graph_version()}"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {_env('WHATSAPP_ACCESS_TOKEN')}",
        "Content-Type": "application/json",
    }


def _friendly(err: dict) -> str:
    code = err.get("code")
    if code in FRIENDLY_ERRORS:
        return FRIENDLY_ERRORS[code]
    subcode = err.get("error_subcode")
    if subcode in FRIENDLY_ERRORS:
        return FRIENDLY_ERRORS[subcode]
    msg = err.get("message") or "WhatsApp API call failed."
    # Never leak tokens
    return msg[:200]


def _parse_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        return f"WhatsApp API returned HTTP {resp.status_code}."
    err = (data or {}).get("error", {})
    return _friendly(err)


def verify_webhook_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    secret = _env("META_APP_SECRET")
    if not secret:
        return False
    if not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    provided = signature_header.split("=", 1)[1].strip()
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


class WhatsAppServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


async def test_connection() -> dict:
    """GET phone-number info. Returns dict with display_phone_number, verified_name."""
    if not credentials_present():
        raise WhatsAppServiceError(
            "WhatsApp credentials are not configured. Add them to the server environment.",
            status_code=400,
        )
    url = f"{_base_url()}/{_env('WHATSAPP_PHONE_NUMBER_ID')}"
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url, headers=_headers())
    if resp.status_code != 200:
        logger.warning("test_connection failed: %s %s", resp.status_code, resp.text)
        raise WhatsAppServiceError(_parse_error(resp))
    return resp.json()


async def send_text_message(to: str, body: str) -> dict:
    if not credentials_present():
        raise WhatsAppServiceError(
            "WhatsApp credentials are not configured.", status_code=400
        )
    url = f"{_base_url()}/{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": normalize_phone_number(to),
        "type": "text",
        "text": {"preview_url": False, "body": body},
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, headers=_headers(), json=payload)
    if resp.status_code >= 400:
        logger.warning("send_text_message failed: %s", resp.status_code)
        raise WhatsAppServiceError(_parse_error(resp))
    return resp.json()


async def send_template_message(to: str, template_name: str, language: str) -> dict:
    if not credentials_present():
        raise WhatsAppServiceError(
            "WhatsApp credentials are not configured.", status_code=400
        )
    url = f"{_base_url()}/{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": normalize_phone_number(to),
        "type": "template",
        "template": {"name": template_name, "language": {"code": language}},
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, headers=_headers(), json=payload)
    if resp.status_code >= 400:
        logger.warning("send_template_message failed: %s", resp.status_code)
        raise WhatsAppServiceError(_parse_error(resp))
    return resp.json()


async def fetch_templates() -> list[dict]:
    if not credentials_present():
        raise WhatsAppServiceError(
            "WhatsApp credentials are not configured.", status_code=400
        )
    url = f"{_base_url()}/{_env('WHATSAPP_BUSINESS_ACCOUNT_ID')}/message_templates"
    params = {"limit": 200}
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=_headers(), params=params)
    if resp.status_code != 200:
        logger.warning("fetch_templates failed: %s", resp.status_code)
        raise WhatsAppServiceError(_parse_error(resp))
    return (resp.json() or {}).get("data", [])


_VARIABLE_RE = re.compile(r"\{\{\s*\d+\s*\}\}")


def template_has_variables(components: list[dict] | None) -> bool:
    if not components:
        return False
    for comp in components:
        text = comp.get("text", "") or ""
        if _VARIABLE_RE.search(text):
            return True
        for btn in comp.get("buttons", []) or []:
            if _VARIABLE_RE.search(btn.get("text", "") or ""):
                return True
    return False


# ---- Webhook payload processors -------------------------------------------------

async def process_incoming_message(db, organization_id: str, value: dict) -> Optional[dict]:
    """Handle a single 'messages' change value. Returns stored message doc or None."""
    contacts = value.get("contacts", []) or []
    messages = value.get("messages", []) or []
    if not messages:
        return None
    msg = messages[0]
    meta_id = msg.get("id")
    if not meta_id:
        return None

    # Idempotency guard
    existing = await db.messages.find_one({"meta_message_id": meta_id})
    if existing:
        return existing

    wa_id = msg.get("from") or ""
    normalized = normalize_phone_number(wa_id)
    profile_name = ""
    if contacts:
        profile_name = ((contacts[0] or {}).get("profile") or {}).get("name", "")

    # Upsert contact
    now_iso = datetime.now(timezone.utc).isoformat()
    contact = await db.contacts.find_one(
        {"organization_id": organization_id, "whatsapp_number": normalized}
    )
    if not contact:
        import uuid
        contact = {
            "_id": str(uuid.uuid4()),
            "organization_id": organization_id,
            "whatsapp_number": normalized,
            "name": profile_name or normalized,
            "profile_name": profile_name,
            "tags": [],
            "opt_in_status": "active",
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        await db.contacts.insert_one(contact)
    contact_id = contact["_id"]

    # Upsert conversation
    import uuid
    ts_raw = msg.get("timestamp")
    try:
        ts_dt = datetime.fromtimestamp(int(ts_raw), tz=timezone.utc)
    except (TypeError, ValueError):
        ts_dt = datetime.now(timezone.utc)
    window_expires = (ts_dt + timedelta(hours=24)).isoformat()

    conv = await db.conversations.find_one(
        {"organization_id": organization_id, "contact_id": contact_id}
    )
    if not conv:
        conv = {
            "_id": str(uuid.uuid4()),
            "organization_id": organization_id,
            "contact_id": contact_id,
            "created_at": now_iso,
            "last_message_at": ts_dt.isoformat(),
            "service_window_expires_at": window_expires,
            "unread_count": 1,
        }
        await db.conversations.insert_one(conv)
    else:
        await db.conversations.update_one(
            {"_id": conv["_id"]},
            {
                "$set": {
                    "last_message_at": ts_dt.isoformat(),
                    "service_window_expires_at": window_expires,
                },
                "$inc": {"unread_count": 1},
            },
        )

    msg_type = msg.get("type", "text")
    if msg_type == "text":
        text = ((msg.get("text") or {}).get("body")) or ""
    else:
        text = "Media message received"

    doc = {
        "_id": str(uuid.uuid4()),
        "organization_id": organization_id,
        "conversation_id": conv["_id"],
        "contact_id": contact_id,
        "meta_message_id": meta_id,
        "direction": "inbound",
        "type": msg_type,
        "text": text,
        "status": "received",
        "timestamp": ts_dt.isoformat(),
        "created_at": now_iso,
    }
    try:
        await db.messages.insert_one(doc)
    except Exception as e:
        # Duplicate — return existing
        logger.info("duplicate message insert prevented: %s", e)
        return await db.messages.find_one({"meta_message_id": meta_id})
    return doc


_STATUS_RANK = {"failed": 0, "sent": 1, "delivered": 2, "read": 3}


async def process_status_update(db, organization_id: str, value: dict) -> Optional[dict]:
    """Handle a single 'statuses' change value. Idempotent + monotonic (no downgrades)."""
    statuses = value.get("statuses", []) or []
    if not statuses:
        return None
    s = statuses[0]
    meta_id = s.get("id")
    new_status = s.get("status")
    if not meta_id or not new_status:
        return None

    # Idempotency via unique (meta_message_id, status)
    import uuid
    event_doc = {
        "_id": str(uuid.uuid4()),
        "organization_id": organization_id,
        "meta_message_id": meta_id,
        "status": new_status,
        "timestamp": s.get("timestamp"),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "errors": s.get("errors", []),
    }
    try:
        await db.status_events.insert_one(event_doc)
    except Exception:
        # duplicate — nothing to do
        return None

    # Update or upsert message. Prevent downgrade.
    existing = await db.messages.find_one({"meta_message_id": meta_id})
    updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if new_status == "failed":
        errs = s.get("errors", []) or []
        err = errs[0] if errs else {}
        updates["error_code"] = err.get("code")
        updates["error_message"] = _friendly(err)
    if existing:
        current = existing.get("status") or "sent"
        if _STATUS_RANK.get(new_status, -1) >= _STATUS_RANK.get(current, -1):
            updates["status"] = new_status
        await db.messages.update_one({"_id": existing["_id"]}, {"$set": updates})
    else:
        # Status arrived before we had the local record: create a stub
        stub = {
            "_id": str(uuid.uuid4()),
            "organization_id": organization_id,
            "meta_message_id": meta_id,
            "direction": "outbound",
            "type": "unknown",
            "text": "",
            "status": new_status,
            "created_at": datetime.now(timezone.utc).isoformat(),
            **{k: v for k, v in updates.items() if k not in ("updated_at",)},
        }
        try:
            await db.messages.insert_one(stub)
        except Exception:
            pass

    # Update campaign_recipient if linked
    await db.campaign_recipients.update_many(
        {"meta_message_id": meta_id},
        {"$set": {"status": new_status, "updated_at": datetime.now(timezone.utc).isoformat()}},
    )
    return event_doc
