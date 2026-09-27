"""MongoDB connection + index setup."""
import os

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

_client: AsyncIOMotorClient | None = None
_db: AsyncIOMotorDatabase | None = None


def get_db() -> AsyncIOMotorDatabase:
    global _client, _db
    if _db is None:
        _client = AsyncIOMotorClient(os.environ["MONGO_URL"])
        _db = _client[os.environ["DB_NAME"]]
    return _db


async def ensure_indexes() -> None:
    db = get_db()
    await db.users.create_index("email", unique=True)
    await db.organizations.create_index("name")
    await db.contacts.create_index(
        [("organization_id", 1), ("whatsapp_number", 1)], unique=True
    )
    await db.conversations.create_index([("organization_id", 1), ("contact_id", 1)])
    await db.messages.create_index("meta_message_id", unique=True, sparse=True)
    await db.messages.create_index([("organization_id", 1), ("conversation_id", 1)])
    await db.whatsapp_templates.create_index(
        [("organization_id", 1), ("name", 1), ("language", 1)], unique=True
    )
    await db.campaigns.create_index([("organization_id", 1), ("created_at", -1)])
    await db.campaign_recipients.create_index([("campaign_id", 1)])
    await db.webhook_events.create_index([("received_at", -1)])
    await db.audit_logs.create_index([("organization_id", 1), ("created_at", -1)])
    await db.password_reset_tokens.create_index("expires_at", expireAfterSeconds=0)
    await db.password_reset_tokens.create_index("token", unique=True)
    await db.status_events.create_index(
        [("meta_message_id", 1), ("status", 1)], unique=True
    )


async def close_db() -> None:
    global _client, _db
    if _client is not None:
        _client.close()
    _client = None
    _db = None
