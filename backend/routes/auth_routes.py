"""Auth routes: signup (single-owner lock), login, logout, me, forgot/reset password."""
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from auth import (
    clear_auth_cookie,
    create_access_token,
    generate_reset_token,
    get_current_user,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from db import get_db
from models import (
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    SignupRequest,
)

logger = logging.getLogger("auth")
router = APIRouter(prefix="/auth", tags=["auth"])


async def _record_audit(db, organization_id: str | None, event: str, meta: dict | None = None) -> None:
    await db.audit_logs.insert_one({
        "_id": str(uuid.uuid4()),
        "organization_id": organization_id,
        "event": event,
        "meta": meta or {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    })


@router.post("/signup")
async def signup(payload: SignupRequest, response: Response):
    db = get_db()
    email = payload.email.lower()

    # Single-owner lock: block if an organization already exists.
    existing_org = await db.organizations.find_one({})
    if existing_org:
        raise HTTPException(
            status_code=403,
            detail="Registration is closed — this workspace already has an owner.",
        )

    if await db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="Email is already registered.")

    org_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    org_doc = {
        "_id": org_id,
        "name": payload.organization_name or f"{payload.name}'s Workspace",
        "created_at": now_iso,
        "owner_user_id": user_id,
    }
    user_doc = {
        "_id": user_id,
        "email": email,
        "password_hash": hash_password(payload.password),
        "name": payload.name,
        "role": "owner",
        "organization_id": org_id,
        "created_at": now_iso,
    }
    await db.organizations.insert_one(org_doc)
    await db.users.insert_one(user_doc)

    token = create_access_token(user_id, email, org_id)
    set_auth_cookie(response, token)
    await _record_audit(db, org_id, "user.signup", {"email": email})

    return {
        "user": {
            "_id": user_id,
            "email": email,
            "name": payload.name,
            "role": "owner",
            "organization_id": org_id,
        },
        "organization": {"_id": org_id, "name": org_doc["name"]},
    }


@router.post("/login")
async def login(payload: LoginRequest, response: Response):
    db = get_db()
    email = payload.email.lower()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(user["_id"], user["email"], user["organization_id"])
    set_auth_cookie(response, token)
    await _record_audit(db, user["organization_id"], "user.login", {"email": email})
    return {
        "user": {
            "_id": user["_id"],
            "email": user["email"],
            "name": user["name"],
            "role": user["role"],
            "organization_id": user["organization_id"],
        }
    }


@router.post("/logout")
async def logout(response: Response, current_user: dict = Depends(get_current_user)):
    clear_auth_cookie(response)
    return {"ok": True}


@router.get("/me")
async def me(current_user: dict = Depends(get_current_user)):
    return {
        "user": {
            "_id": current_user["_id"],
            "email": current_user["email"],
            "name": current_user["name"],
            "role": current_user["role"],
            "organization_id": current_user["organization_id"],
        }
    }


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    """Always returns generic success. Reset link logged to server only."""
    db = get_db()
    email = payload.email.lower()
    user = await db.users.find_one({"email": email})
    if user:
        token = generate_reset_token()
        expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        await db.password_reset_tokens.insert_one({
            "_id": str(uuid.uuid4()),
            "token": token,
            "user_id": user["_id"],
            "used": False,
            "expires_at": expires_at,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
        reset_link = f"{base}/reset-password?token={token}"
        # Log ONLY (never leak in API response, never email)
        logger.info("[PASSWORD_RESET] user=%s link=%s", email, reset_link)
    return {"ok": True, "message": "If an account exists, a reset link has been generated."}


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest):
    db = get_db()
    doc = await db.password_reset_tokens.find_one({"token": payload.token})
    if not doc or doc.get("used"):
        raise HTTPException(status_code=400, detail="Reset link is invalid or already used.")
    expires = doc.get("expires_at")
    if isinstance(expires, str):
        expires = datetime.fromisoformat(expires)
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires and expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Reset link has expired.")
    await db.users.update_one(
        {"_id": doc["user_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password)}},
    )
    await db.password_reset_tokens.update_one(
        {"_id": doc["_id"]}, {"$set": {"used": True}}
    )
    return {"ok": True, "message": "Password updated. You can now log in."}
