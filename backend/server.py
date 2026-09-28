"""FastAPI entrypoint — WhatsApp Marketing MVP, Phase 1."""
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import logging
import os
import re

from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware

from db import close_db, ensure_indexes, get_db
from routes.auth_routes import router as auth_router
from routes.campaign_routes import router as campaign_router
from routes.contact_routes import router as contact_router
from routes.conversation_routes import router as conversation_router
from routes.dashboard_routes import router as dashboard_router
from routes.settings_routes import router as settings_router
from routes.template_routes import router as template_router
from routes.webhook_routes import router as webhook_router
from seed import seed_owner_and_demo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class _RedactSecretsFilter(logging.Filter):
    """Redact Meta secrets that could appear in access log query strings."""
    _pat = re.compile(r"(hub\.verify_token=)[^&\s\"']+", re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            if "hub.verify_token=" in msg:
                record.args = ()
                record.msg = self._pat.sub(r"\1<redacted>", msg)
        except Exception:
            pass
        return True


for _name in ("uvicorn.access", "uvicorn.error", "uvicorn", "fastapi"):
    logging.getLogger(_name).addFilter(_RedactSecretsFilter())

app = FastAPI(
    title="WhatsApp Marketing MVP",
    version="0.1.0",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)
api_router = APIRouter(prefix="/api")


@api_router.get("/")
async def root():
    return {"message": "ok", "service": "whatsapp-marketing-mvp"}


@api_router.get("/health")
async def health():
    return {"status": "ok"}


api_router.include_router(auth_router)
api_router.include_router(campaign_router)
api_router.include_router(contact_router)
api_router.include_router(conversation_router)
api_router.include_router(dashboard_router)
api_router.include_router(settings_router)
api_router.include_router(template_router)
api_router.include_router(webhook_router)
app.include_router(api_router)


# CORS — same-origin browser calls don't need this, but keep permissive for curl/dev.
_cors_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
if _cors_origins == ["*"]:
    # With credentials the browser rejects wildcard; we mirror origin at runtime.
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=".*",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.on_event("startup")
async def on_startup():
    await ensure_indexes()
    try:
        await seed_owner_and_demo()
    except Exception as e:
        logger.exception("startup seed failed: %s", e)


@app.on_event("shutdown")
async def on_shutdown():
    # NOTE: intentionally do NOT close the motor client here. In test sessions the
    # FastAPI app object is reused across TestClient instances and closing the pool
    # here races the anyio portal shutdown, producing AutoReconnect flakes. The
    # process exit reclaims the sockets.
    return None
