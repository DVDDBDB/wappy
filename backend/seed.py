"""One-shot seeding: owner + demo contacts/conversations for a fresh workspace."""
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from auth import hash_password
from db import get_db

logger = logging.getLogger("seed")


async def seed_owner_and_demo() -> None:
    db = get_db()
    email = (os.environ.get("OWNER_EMAIL") or "").lower().strip()
    password = os.environ.get("OWNER_PASSWORD") or ""
    name = os.environ.get("OWNER_NAME") or "Workspace Owner"
    org_name = os.environ.get("ORG_NAME") or "My Workspace"
    if not email or not password:
        logger.info("[seed] OWNER_EMAIL/OWNER_PASSWORD not set — skipping owner seed")
        return

    existing_org = await db.organizations.find_one({})
    if existing_org:
        logger.info("[seed] organization already exists — skipping owner seed")
        org_id = existing_org["_id"]
    else:
        org_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        await db.organizations.insert_one({
            "_id": org_id,
            "name": org_name,
            "created_at": now_iso,
            "owner_user_id": user_id,
        })
        await db.users.insert_one({
            "_id": user_id,
            "email": email,
            "password_hash": hash_password(password),
            "name": name,
            "role": "owner",
            "organization_id": org_id,
            "created_at": now_iso,
        })
        logger.info("[seed] created owner user %s in org %s", email, org_id)

    await _seed_demo_data(db, org_id)
    _write_test_credentials(email, password, org_id)


async def _seed_demo_data(db, org_id: str) -> None:
    existing = await db.contacts.find_one({"organization_id": org_id, "is_demo": True})
    if existing:
        return
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    demo_contacts = [
        {"name": "DEMO: Priya Kumar", "whatsapp_number": "15550001111"},
        {"name": "DEMO: Marcus Ade", "whatsapp_number": "15550001112"},
        {"name": "DEMO: Sofia Lin", "whatsapp_number": "15550001113"},
        {"name": "DEMO: Jamie Walsh", "whatsapp_number": "15550001114"},
    ]
    contact_ids: list[str] = []
    for c in demo_contacts:
        cid = str(uuid.uuid4())
        await db.contacts.insert_one({
            "_id": cid,
            "organization_id": org_id,
            "name": c["name"],
            "whatsapp_number": c["whatsapp_number"],
            "profile_name": c["name"],
            "tags": ["demo"],
            "opt_in_status": "active",
            "is_demo": True,
            "created_at": now_iso,
            "updated_at": now_iso,
        })
        contact_ids.append(cid)

    conversations = [
        {"contact_id": contact_ids[0], "messages": [
            ("inbound", "Hi! Is the summer sale still on?", 5),
            ("outbound", "Yes! Until Friday. Want the link?", 4),
            ("inbound", "Please send it 🙂", 3),
        ]},
        {"contact_id": contact_ids[1], "messages": [
            ("inbound", "Order status?", 20),
            ("outbound", "Shipping today. Tracking coming shortly.", 15),
        ]},
    ]
    for conv in conversations:
        conv_id = str(uuid.uuid4())
        last_ts = now
        for direction, text, mins_ago in conv["messages"]:
            ts = now - timedelta(minutes=mins_ago)
            last_ts = max(last_ts, ts) if direction == "inbound" else last_ts
            await db.messages.insert_one({
                "_id": str(uuid.uuid4()),
                "organization_id": org_id,
                "conversation_id": conv_id,
                "contact_id": conv["contact_id"],
                "direction": direction,
                "type": "text",
                "text": text,
                "status": "delivered",
                "is_demo": True,
                "timestamp": ts.isoformat(),
                "created_at": ts.isoformat(),
            })
        await db.conversations.insert_one({
            "_id": conv_id,
            "organization_id": org_id,
            "contact_id": conv["contact_id"],
            "last_message_at": last_ts.isoformat(),
            "service_window_expires_at": (last_ts + timedelta(hours=24)).isoformat(),
            "unread_count": 1,
            "is_demo": True,
            "created_at": now_iso,
        })
    logger.info("[seed] demo contacts + conversations created for org %s", org_id)


def _write_test_credentials(email: str, password: str, org_id: str) -> None:
    """Write test credentials for the automated tester."""
    memory_dir = Path("/app/memory")
    memory_dir.mkdir(parents=True, exist_ok=True)
    content = f"""# Test Credentials — Phase 1 (WhatsApp Marketing MVP)

## Owner (single-tenant lock)
- Email: `{email}`
- Password: `{password}`
- Role: owner
- Organization ID: `{org_id}`

## Notes
- First signup is auto-seeded at server startup using these values. Because of the
  single-owner lock, any signup attempt with a different email should return HTTP 403
  with the message "Registration is closed — this workspace already has an owner."
- Login endpoint: POST /api/auth/login
- Current user: GET /api/auth/me
- Logout: POST /api/auth/logout
- Forgot password: POST /api/auth/forgot-password (reset link logged to backend server logs only)
- Reset password: POST /api/auth/reset-password
- Auth uses httpOnly cookie `access_token`. When using curl:
  `curl -c cookies.txt -X POST .../api/auth/login ...` then
  `curl -b cookies.txt .../api/auth/me`
"""
    (memory_dir / "test_credentials.md").write_text(content)
    logger.info("[seed] wrote /app/memory/test_credentials.md")
