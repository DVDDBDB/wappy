"""Phase 2 backend tests — Contacts + Inbox send/mark-read."""
import asyncio
import io
import os
import uuid
from datetime import datetime, timedelta, timezone

from motor.motor_asyncio import AsyncIOMotorClient


async def _with_db(op):
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        return await op(client[os.environ["DB_NAME"]])
    finally:
        client.close()


def _run(coro):
    return asyncio.run(coro)


def _bootstrap_org_and_login(client) -> None:
    r = client.post("/api/auth/signup", json={
        "email": "test-owner@wappyapp.com",
        "password": "OwnerPass123!",
        "name": "Test Owner",
        "organization_name": "Test Org",
    })
    assert r.status_code == 200, r.text


async def _make_conv_and_contact(window_hours_from_now: float) -> str:
    async def op(db):
        org = await db.organizations.find_one({})
        assert org is not None
        contact_id = str(uuid.uuid4())
        conv_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(hours=window_hours_from_now)).isoformat()
        await db.contacts.insert_one({
            "_id": contact_id,
            "organization_id": org["_id"],
            "name": "Convo Contact",
            "whatsapp_number": "15559997777",
            "opt_in_status": "active",
            "tags": [],
            "created_at": now.isoformat(),
        })
        await db.conversations.insert_one({
            "_id": conv_id,
            "organization_id": org["_id"],
            "contact_id": contact_id,
            "last_message_at": now.isoformat(),
            "service_window_expires_at": expires,
            "unread_count": 3,
            "created_at": now.isoformat(),
        })
        return conv_id
    return await _with_db(op)


# --- Contacts: normalization + validation --------------------------------

def test_contact_create_normalizes_number(client):
    _bootstrap_org_and_login(client)
    r = client.post("/api/contacts", json={
        "name": "Alice",
        "whatsapp_number": "+1 555 000 1111",
    })
    assert r.status_code == 200, r.text
    assert r.json()["contact"]["whatsapp_number"] == "15550001111"


def test_contact_create_rejects_invalid_number(client):
    _bootstrap_org_and_login(client)
    r = client.post("/api/contacts", json={
        "name": "Bob",
        "whatsapp_number": "12345",
    })
    assert r.status_code == 400
    assert "valid international number" in r.json()["detail"].lower()


def test_contact_duplicate_rejected(client):
    _bootstrap_org_and_login(client)
    payload = {"name": "Alice", "whatsapp_number": "+1 555 000 1111"}
    assert client.post("/api/contacts", json=payload).status_code == 200
    r2 = client.post("/api/contacts", json={"name": "Alice2", "whatsapp_number": "1-555-000-1111"})
    assert r2.status_code == 409


# --- CSV import counts ----------------------------------------------------

def test_contact_csv_import_counts(client):
    _bootstrap_org_and_login(client)
    assert client.post("/api/contacts", json={
        "name": "Existing", "whatsapp_number": "+1 555 000 2222",
    }).status_code == 200

    csv_body = (
        "name,whatsapp_number,email,tags,opt_in_status,opt_in_source,notes\n"
        "New Person,+1 555 000 3333,new@example.com,vip,active,csv,\n"
        "Duplicate,+1 555 000 2222,,,,,\n"
        "Bad Row,123,,,,,\n"
    ).encode()

    r = client.post(
        "/api/contacts/import",
        files={"file": ("import.csv", io.BytesIO(csv_body), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["added"] == 1
    assert data["skipped"] == 1
    assert len(data["invalid"]) == 1
    assert data["invalid"][0]["row"] == 4


# --- Send: window enforcement + not-configured graceful fail --------------

def test_send_text_closed_window_rejected(client):
    _bootstrap_org_and_login(client)
    conv_id = _run(_make_conv_and_contact(-1))
    r = client.post(f"/api/conversations/{conv_id}/send", json={"text": "hey"})
    assert r.status_code == 400
    assert "24-hour service window has closed" in r.json()["detail"]


def test_send_text_open_window_records_failed_when_not_configured(client, monkeypatch):
    _bootstrap_org_and_login(client)
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")

    conv_id = _run(_make_conv_and_contact(1))
    r = client.post(f"/api/conversations/{conv_id}/send", json={"text": "hello"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is False
    assert "not configured" in data["message"].lower()
    assert data["recorded_message"]["status"] == "failed"

    async def count_op(db):
        return await db.messages.count_documents({
            "conversation_id": conv_id,
            "status": "failed",
            "direction": "outbound",
        })
    assert _run(_with_db(count_op)) == 1


# --- Mark-read -------------------------------------------------------------

def test_mark_read_resets_unread(client):
    _bootstrap_org_and_login(client)
    conv_id = _run(_make_conv_and_contact(1))

    r = client.post(f"/api/conversations/{conv_id}/mark-read")
    assert r.status_code == 200

    async def op(db):
        return await db.conversations.find_one({"_id": conv_id})
    cv = _run(_with_db(op))
    assert cv["unread_count"] == 0
