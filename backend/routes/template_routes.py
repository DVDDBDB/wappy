"""Templates read-only routes. Synced via Settings → Sync Templates (already built)."""
from fastapi import APIRouter, Depends

from auth import get_current_user
from db import get_db

router = APIRouter(prefix="/templates", tags=["templates"])


def _extract_body(components):
    if not components:
        return None, None
    header = None
    body = None
    for c in components:
        kind = (c.get("type") or "").upper()
        if kind == "HEADER":
            header = c.get("format") or c.get("type")
        if kind == "BODY":
            body = c.get("text")
    return header, body


@router.get("")
async def list_templates(user: dict = Depends(get_current_user)):
    db = get_db()
    docs = await db.whatsapp_templates.find(
        {"organization_id": user["organization_id"]}
    ).sort([("name", 1), ("language", 1)]).to_list(length=1000)
    org = await db.organizations.find_one({"_id": user["organization_id"]}) or {}
    out = []
    for d in docs:
        header, body = _extract_body(d.get("components"))
        status = d.get("status")
        has_vars = bool(d.get("has_variables"))
        sendable = status == "APPROVED" and not has_vars
        out.append({
            "name": d.get("name"),
            "language": d.get("language"),
            "category": d.get("category"),
            "status": status,
            "header_type": header,
            "body_preview": (body or "")[:280],
            "has_variables": has_vars,
            "sendable": sendable,
            "updated_at": d.get("updated_at"),
        })
    return {
        "templates": out,
        "last_synced_at": org.get("last_templates_synced_at"),
    }
