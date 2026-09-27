"""Phase 1 backend tests — webhook, storage, campaign validation."""
import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from services.campaign_service import (
    CampaignValidationError,
    validate_recipients,
)

VERIFY_TOKEN = os.environ["WHATSAPP_VERIFY_TOKEN"]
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


async def _ensure_org_impl() -> str:
    async def op(db):
        org_id = str(uuid.uuid4())
        await db.organizations.insert_one({"_id": org_id, "name": "Test Org"})
        return org_id
    return await _with_db(op)


# --- 1. Webhook GET verify success -----------------------------------------------
def test_webhook_verify_success(client):
    r = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": VERIFY_TOKEN,
            "hub.challenge": "42",
        },
    )
    assert r.status_code == 200
    assert r.text == "42"


# --- 2. Webhook GET verify failure ------------------------------------------------
def test_webhook_verify_failure(client):
    r = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "42",
        },
    )
    assert r.status_code == 403


def _incoming_text_payload(meta_id: str, wa_id: str = "15551234567", text: str = "hello") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "WABA_ID",
            "changes": [{
                "field": "messages",
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {"display_phone_number": "1", "phone_number_id": "PNID"},
                    "contacts": [{"profile": {"name": "Tester"}, "wa_id": wa_id}],
                    "messages": [{
                        "id": meta_id,
                        "from": wa_id,
                        "timestamp": str(int(time.time())),
                        "type": "text",
                        "text": {"body": text},
                    }],
                },
            }],
        }],
    }


# --- 3. Duplicate webhook prevention ---------------------------------------------
def test_duplicate_webhook_prevention(client):
    _run(_ensure_org_impl())
    meta_id = "wamid.TEST_DUP_001"
    body = json.dumps(_incoming_text_payload(meta_id)).encode()
    headers = {"X-Hub-Signature-256": _sign(body), "Content-Type": "application/json"}

    r1 = client.post("/api/whatsapp/webhook", content=body, headers=headers)
    r2 = client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200

    async def op(db):
        return await db.messages.count_documents({"meta_message_id": meta_id})
    count = _run(_with_db(op))
    assert count == 1


# --- 4. Incoming text storage (contact + conversation + message) ------------------
def test_incoming_text_storage(client):
    _run(_ensure_org_impl())
    meta_id = "wamid.TEST_IN_001"
    payload = _incoming_text_payload(meta_id, wa_id="15559998888", text="Hi there!")
    body = json.dumps(payload).encode()
    headers = {"X-Hub-Signature-256": _sign(body), "Content-Type": "application/json"}
    r = client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    async def op(db):
        contact = await db.contacts.find_one({"whatsapp_number": "15559998888"})
        conv = await db.conversations.find_one({"contact_id": contact["_id"]}) if contact else None
        msg = await db.messages.find_one({"meta_message_id": meta_id})
        return contact, conv, msg

    contact, conv, msg = _run(_with_db(op))
    assert contact is not None
    assert contact["opt_in_status"] == "active"
    assert conv is not None
    assert conv["unread_count"] >= 1
    assert msg is not None
    assert msg["direction"] == "inbound"
    assert msg["text"] == "Hi there!"


# --- 5. Message status update -----------------------------------------------------
def test_message_status_update(client):
    async def setup_op(db):
        org_id = str(uuid.uuid4())
        await db.organizations.insert_one({"_id": org_id, "name": "Test Org"})
        await db.messages.insert_one({
            "_id": str(uuid.uuid4()),
            "organization_id": org_id,
            "meta_message_id": "wamid.TEST_STAT_001",
            "direction": "outbound",
            "type": "text",
            "text": "hello",
            "status": "sent",
        })
    _run(_with_db(setup_op))

    def _status_payload(status: str) -> bytes:
        return json.dumps({
            "object": "whatsapp_business_account",
            "entry": [{"id": "WABA_ID", "changes": [{"field": "messages", "value": {
                "messaging_product": "whatsapp",
                "metadata": {"display_phone_number": "1", "phone_number_id": "PNID"},
                "statuses": [{
                    "id": "wamid.TEST_STAT_001",
                    "status": status,
                    "timestamp": str(int(time.time())),
                    "recipient_id": "15551234567",
                }],
            }}]}],
        }).encode()

    for st in ["delivered", "read"]:
        body = _status_payload(st)
        r = client.post("/api/whatsapp/webhook", content=body, headers={
            "X-Hub-Signature-256": _sign(body),
            "Content-Type": "application/json",
        })
        assert r.status_code == 200

    async def check_read(db):
        return await db.messages.find_one({"meta_message_id": "wamid.TEST_STAT_001"})
    msg = _run(_with_db(check_read))
    assert msg["status"] == "read"

    # No downgrade: apply delivered again — should stay "read"
    body = _status_payload("delivered")
    client.post("/api/whatsapp/webhook", content=body, headers={
        "X-Hub-Signature-256": _sign(body),
        "Content-Type": "application/json",
    })
    msg = _run(_with_db(check_read))
    assert msg["status"] == "read"


# --- 6. Opt-in restriction --------------------------------------------------------
def test_opt_in_restriction(client):
    async def op(db):
        org_id = str(uuid.uuid4())
        await db.organizations.insert_one({"_id": org_id, "name": "Test Org"})
        active_id = str(uuid.uuid4())
        blocked_id = str(uuid.uuid4())
        await db.contacts.insert_many([
            {"_id": active_id, "organization_id": org_id, "whatsapp_number": "1", "opt_in_status": "active"},
            {"_id": blocked_id, "organization_id": org_id, "whatsapp_number": "2", "opt_in_status": "unsubscribed"},
        ])
        contacts = await validate_recipients(db, org_id, [active_id])
        assert len(contacts) == 1
        try:
            await validate_recipients(db, org_id, [active_id, blocked_id])
            assert False, "expected CampaignValidationError"
        except CampaignValidationError:
            pass
    _run(_with_db(op))


# --- 7. 10-recipient limit --------------------------------------------------------
def test_recipient_limit(client):
    async def op(db):
        org_id = str(uuid.uuid4())
        await db.organizations.insert_one({"_id": org_id, "name": "Test Org"})
        ids = []
        for i in range(11):
            cid = str(uuid.uuid4())
            ids.append(cid)
            await db.contacts.insert_one({
                "_id": cid,
                "organization_id": org_id,
                "whatsapp_number": f"1555000{i:04d}",
                "opt_in_status": "active",
            })
        try:
            await validate_recipients(db, org_id, ids)
            assert False, "expected CampaignValidationError"
        except CampaignValidationError as e:
            assert "10" in str(e)
    _run(_with_db(op))


# --- Bonus sanity: missing META_APP_SECRET -> 503 --------------------------------
def test_webhook_missing_app_secret(client, monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", "")
    r = client.post("/api/whatsapp/webhook", json={"ping": 1})
    assert r.status_code == 503


def test_webhook_invalid_signature(client):
    body = json.dumps(_incoming_text_payload("wamid.BAD_SIG")).encode()
    r = client.post("/api/whatsapp/webhook", content=body, headers={
        "X-Hub-Signature-256": "sha256=deadbeef",
        "Content-Type": "application/json",
    })
    assert r.status_code == 401
