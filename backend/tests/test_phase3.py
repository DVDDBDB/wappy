"""Phase 3 backend tests — campaigns + dashboard + webhook wiring."""
import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorClient

APP_SECRET = os.environ["META_APP_SECRET"]


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()


async def _with_db(op):
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        return await op(client[os.environ["DB_NAME"]])
    finally:
        client.close()


def _run(coro):
    return asyncio.run(coro)


def _bootstrap(client) -> None:
    r = client.post("/api/auth/signup", json={
        "email": "test-owner@wappyapp.com",
        "password": "OwnerPass123!",
        "name": "Test Owner",
        "organization_name": "Test Org",
    })
    assert r.status_code == 200, r.text


def _seed_org_with_template(status: str = "APPROVED", has_vars: bool = False):
    async def op(db):
        org = await db.organizations.find_one({})
        assert org is not None
        await db.whatsapp_templates.insert_one({
            "_id": str(uuid.uuid4()),
            "organization_id": org["_id"],
            "name": "hello_world",
            "language": "en_US",
            "status": status,
            "has_variables": has_vars,
            "components": [{"type": "BODY", "text": "Hello, world!"}],
        })
    _run(_with_db(op))


def _seed_contacts(n: int, active: bool = True) -> list[str]:
    ids: list[str] = []

    async def op(db):
        org = await db.organizations.find_one({})
        for i in range(n):
            cid = str(uuid.uuid4())
            ids.append(cid)
            await db.contacts.insert_one({
                "_id": cid,
                "organization_id": org["_id"],
                "name": f"Contact {i}",
                "whatsapp_number": f"1555000{i:04d}",
                "opt_in_status": "active" if active else "inactive",
                "tags": [],
            })
    _run(_with_db(op))
    return ids


# --- Campaign create draft persisted --------------------------------------------

def test_campaign_create_draft_persisted(client):
    _bootstrap(client)
    _seed_org_with_template()
    ids = _seed_contacts(3)
    r = client.post("/api/campaigns", json={
        "name": "Launch blast",
        "template_name": "hello_world",
        "template_language": "en_US",
        "contact_ids": ids,
    })
    assert r.status_code == 200, r.text
    campaign = r.json()["campaign"]
    assert campaign["status"] == "draft"
    assert campaign["counts"]["total"] == 3
    assert campaign["counts"]["pending"] == 3

    # Detail endpoint returns per-recipient view
    r2 = client.get(f"/api/campaigns/{campaign['id']}")
    assert r2.status_code == 200
    data = r2.json()
    assert len(data["recipients"]) == 3


# --- 11 recipients rejected -----------------------------------------------------

def test_campaign_11_recipients_rejected(client):
    _bootstrap(client)
    _seed_org_with_template()
    ids = _seed_contacts(11)
    r = client.post("/api/campaigns", json={
        "name": "Too many",
        "template_name": "hello_world",
        "template_language": "en_US",
        "contact_ids": ids,
    })
    assert r.status_code == 422 or r.status_code == 400, r.text


# --- Non-opted-in contact rejected ---------------------------------------------

def test_campaign_non_optin_rejected(client):
    _bootstrap(client)
    _seed_org_with_template()
    active = _seed_contacts(1, active=True)
    inactive = _seed_contacts(1, active=False)
    r = client.post("/api/campaigns", json={
        "name": "Mixed",
        "template_name": "hello_world",
        "template_language": "en_US",
        "contact_ids": active + inactive,
    })
    assert r.status_code == 400, r.text
    assert "opt_in_status" in r.json()["detail"].lower() or "opted" in r.json()["detail"].lower()


# --- Send with Meta not configured → all failed --------------------------------

def test_campaign_send_not_configured_marks_failed(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
    _bootstrap(client)
    _seed_org_with_template()
    ids = _seed_contacts(3)
    r = client.post("/api/campaigns", json={
        "name": "Blast",
        "template_name": "hello_world",
        "template_language": "en_US",
        "contact_ids": ids,
    })
    assert r.status_code == 200, r.text
    cid = r.json()["campaign"]["id"]

    r2 = client.post(f"/api/campaigns/{cid}/send")
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["campaign"]["status"] == "completed_with_failures"
    assert body["campaign"]["counts"]["failed"] == 3
    assert body["campaign"]["counts"]["sent"] == 0
    for rec in body["recipients"]:
        assert rec["status"] == "failed"
        assert "not configured" in (rec["error_message"] or "").lower()


# --- Dashboard metrics ----------------------------------------------------------

def test_dashboard_metrics_counts(client):
    _bootstrap(client)
    # Seed 2 contacts, 1 conversation, 1 outbound sent, 1 outbound failed
    ids = _seed_contacts(2)

    async def op(db):
        org = await db.organizations.find_one({})
        conv_id = str(uuid.uuid4())
        await db.conversations.insert_one({
            "_id": conv_id,
            "organization_id": org["_id"],
            "contact_id": ids[0],
            "last_message_at": datetime.now(timezone.utc).isoformat(),
            "service_window_expires_at": datetime.now(timezone.utc).isoformat(),
            "unread_count": 0,
        })
        for status in ("sent", "delivered", "read", "failed"):
            await db.messages.insert_one({
                "_id": str(uuid.uuid4()),
                "organization_id": org["_id"],
                "conversation_id": conv_id,
                "contact_id": ids[0],
                "direction": "outbound",
                "type": "text",
                "text": "hi",
                "status": status,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
    _run(_with_db(op))

    r = client.get("/api/dashboard/metrics")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["connection_status"] == "not_configured"
    t = data["totals"]
    assert t["contacts"] == 2
    assert t["conversations"] == 1
    assert t["sent"] == 1
    assert t["delivered"] == 1
    assert t["read"] == 1
    assert t["failed"] == 1
    assert len(data["recent_conversations"]) == 1


# --- Webhook status event updates campaign_recipients + counts -----------------

def test_webhook_status_updates_campaign_recipient(client):
    _bootstrap(client)

    async def setup_op(db):
        org = await db.organizations.find_one({})
        campaign_id = str(uuid.uuid4())
        await db.campaigns.insert_one({
            "_id": campaign_id,
            "organization_id": org["_id"],
            "name": "T",
            "template_name": "hello_world",
            "template_language": "en_US",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        })
        contact_id = str(uuid.uuid4())
        await db.contacts.insert_one({
            "_id": contact_id,
            "organization_id": org["_id"],
            "whatsapp_number": "15550009999",
            "name": "T",
            "opt_in_status": "active",
        })
        await db.campaign_recipients.insert_one({
            "_id": str(uuid.uuid4()),
            "organization_id": org["_id"],
            "campaign_id": campaign_id,
            "contact_id": contact_id,
            "status": "sent",
            "meta_message_id": "wamid.CAMP_STATUS_001",
        })
        return campaign_id
    campaign_id = _run(_with_db(setup_op))

    payload = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "1", "phone_number_id": "PNID"},
            "statuses": [{
                "id": "wamid.CAMP_STATUS_001",
                "status": "delivered",
                "timestamp": str(int(time.time())),
                "recipient_id": "15550009999",
            }],
        }}]}],
    }
    body = json.dumps(payload).encode()
    r = client.post("/api/whatsapp/webhook", content=body, headers={
        "X-Hub-Signature-256": _sign(body),
        "Content-Type": "application/json",
    })
    assert r.status_code == 200

    r2 = client.get(f"/api/campaigns/{campaign_id}")
    assert r2.status_code == 200
    data = r2.json()
    assert data["campaign"]["counts"]["delivered"] == 1
    assert data["recipients"][0]["status"] == "delivered"
