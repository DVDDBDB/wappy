"""Pytest fixtures — use a dedicated DB, real Meta payloads, no Meta API calls."""
import os
import sys
from pathlib import Path

# Point tests at a dedicated Mongo database + minimal Meta env before importing server.
# xdist runs tests in parallel workers — give each worker its own DB so they don't collide.
_worker_id = os.environ.get("PYTEST_XDIST_WORKER", "solo")
os.environ["DB_NAME"] = os.environ.get(
    "PYTEST_DB_NAME", f"test_whatsapp_mvp_pytest_{_worker_id}"
)
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ["META_APP_SECRET"] = "test-app-secret"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "test-verify-token"
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-please-change")
os.environ.setdefault("META_GRAPH_API_VERSION", "v23.0")
os.environ.setdefault("PUBLIC_BASE_URL", "http://testserver")
# Force seed skip regardless of what .env says
os.environ["OWNER_EMAIL"] = ""
os.environ["OWNER_PASSWORD"] = ""

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

import asyncio
import pytest
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient

from server import app  # noqa: E402


async def _wipe_impl():
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        db = client[os.environ["DB_NAME"]]
        for c in await db.list_collection_names():
            await db[c].drop()
    finally:
        client.close()


def _reset_db_singleton():
    import db as _db_mod
    _db_mod._client = None
    _db_mod._db = None


@pytest.fixture(scope="function", autouse=True)
def clean_db():
    asyncio.run(_wipe_impl())
    yield


@pytest.fixture(scope="session")
def client():
    # Session-scoped TestClient so the anyio portal loop (and motor connection pool
    # bound to it) live for the whole test run. DB isolation is done per-test by
    # `clean_db` which wipes collections.
    with TestClient(app, base_url="https://testserver") as c:
        yield c
