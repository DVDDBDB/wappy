"""Contact routes: CRUD, CSV import/export."""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field

from auth import get_current_user
from db import get_db
from services.contact_service import (
    CSV_HEADERS,
    ContactValidationError,
    contacts_to_csv,
    now_iso,
    parse_csv_rows,
    parse_tags,
    validate_whatsapp_number,
)

router = APIRouter(prefix="/contacts", tags=["contacts"])


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    whatsapp_number: str = Field(min_length=1, max_length=32)
    email: Optional[EmailStr] = None
    tags: list[str] = []
    opt_in_status: str = Field(default="inactive", pattern="^(active|inactive|unsubscribed)$")
    opt_in_source: Optional[str] = None
    opt_in_date: Optional[str] = None
    notes: Optional[str] = None


class ContactUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    whatsapp_number: Optional[str] = Field(default=None, min_length=1, max_length=32)
    email: Optional[EmailStr] = None
    tags: Optional[list[str]] = None
    opt_in_status: Optional[str] = Field(default=None, pattern="^(active|inactive|unsubscribed)$")
    opt_in_source: Optional[str] = None
    opt_in_date: Optional[str] = None
    notes: Optional[str] = None


def _public(doc: dict) -> dict:
    return {
        "id": doc["_id"],
        "name": doc.get("name", ""),
        "whatsapp_number": doc.get("whatsapp_number", ""),
        "email": doc.get("email"),
        "tags": doc.get("tags", []) or [],
        "opt_in_status": doc.get("opt_in_status", "inactive"),
        "opt_in_source": doc.get("opt_in_source"),
        "opt_in_date": doc.get("opt_in_date"),
        "notes": doc.get("notes"),
        "is_demo": bool(doc.get("is_demo", False)),
        "last_message_at": doc.get("last_message_at"),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


async def _attach_last_message(db, org_id: str, contacts: list[dict]) -> list[dict]:
    ids = [c["_id"] for c in contacts]
    if not ids:
        return contacts
    convs = await db.conversations.find(
        {"organization_id": org_id, "contact_id": {"$in": ids}}
    ).to_list(length=len(ids) + 1)
    by_contact = {c["contact_id"]: c.get("last_message_at") for c in convs}
    for c in contacts:
        c["last_message_at"] = by_contact.get(c["_id"])
    return contacts


@router.get("")
async def list_contacts(
    search: Optional[str] = Query(default=None),
    user: dict = Depends(get_current_user),
):
    db = get_db()
    q: dict = {"organization_id": user["organization_id"]}
    if search:
        s = search.strip()
        q["$or"] = [
            {"name": {"$regex": s, "$options": "i"}},
            {"whatsapp_number": {"$regex": s, "$options": "i"}},
            {"email": {"$regex": s, "$options": "i"}},
        ]
    docs = await db.contacts.find(q).sort("name", 1).to_list(length=1000)
    docs = await _attach_last_message(db, user["organization_id"], docs)
    return {"contacts": [_public(d) for d in docs]}


@router.post("")
async def create_contact(payload: ContactCreate, user: dict = Depends(get_current_user)):
    db = get_db()
    try:
        number = validate_whatsapp_number(payload.whatsapp_number)
    except ContactValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))

    existing = await db.contacts.find_one({
        "organization_id": user["organization_id"],
        "whatsapp_number": number,
    })
    if existing:
        raise HTTPException(status_code=409, detail="A contact with this WhatsApp number already exists.")

    doc = {
        "_id": str(uuid.uuid4()),
        "organization_id": user["organization_id"],
        "name": payload.name.strip(),
        "whatsapp_number": number,
        "email": payload.email,
        "tags": payload.tags or [],
        "opt_in_status": payload.opt_in_status,
        "opt_in_source": payload.opt_in_source,
        "opt_in_date": payload.opt_in_date,
        "notes": payload.notes,
        "is_demo": False,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.contacts.insert_one(doc)
    return {"contact": _public(doc)}


@router.get("/export")
async def export_contacts(user: dict = Depends(get_current_user)):
    db = get_db()
    docs = await db.contacts.find(
        {"organization_id": user["organization_id"]}
    ).sort("name", 1).to_list(length=100000)
    body = contacts_to_csv(docs)
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="contacts.csv"'},
    )


@router.post("/import")
async def import_contacts(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    try:
        rows = parse_csv_rows(content)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not parse the CSV file.")

    added = 0
    skipped = 0
    invalid: list[dict] = []
    db = get_db()

    for idx, row in enumerate(rows, start=2):  # header is line 1
        name = (row.get("name") or "").strip()
        raw_number = (row.get("whatsapp_number") or "").strip()
        if not name or not raw_number:
            invalid.append({"row": idx, "reason": "Missing name or WhatsApp number."})
            continue
        try:
            number = validate_whatsapp_number(raw_number)
        except ContactValidationError as e:
            invalid.append({"row": idx, "reason": str(e)})
            continue

        existing = await db.contacts.find_one({
            "organization_id": user["organization_id"],
            "whatsapp_number": number,
        })
        if existing:
            skipped += 1
            continue

        opt_in = (row.get("opt_in_status") or "inactive").strip().lower()
        if opt_in not in ("active", "inactive", "unsubscribed"):
            opt_in = "inactive"
        doc = {
            "_id": str(uuid.uuid4()),
            "organization_id": user["organization_id"],
            "name": name,
            "whatsapp_number": number,
            "email": (row.get("email") or "").strip() or None,
            "tags": parse_tags(row.get("tags")),
            "opt_in_status": opt_in,
            "opt_in_source": (row.get("opt_in_source") or "").strip() or None,
            "notes": (row.get("notes") or "").strip() or None,
            "is_demo": False,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        await db.contacts.insert_one(doc)
        added += 1

    return {"added": added, "skipped": skipped, "invalid": invalid, "csv_headers": CSV_HEADERS}


@router.get("/{contact_id}")
async def get_contact(contact_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    doc = await db.contacts.find_one(
        {"_id": contact_id, "organization_id": user["organization_id"]}
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Contact not found.")
    docs = await _attach_last_message(db, user["organization_id"], [doc])
    return {"contact": _public(docs[0])}


@router.put("/{contact_id}")
async def update_contact(
    contact_id: str,
    payload: ContactUpdate,
    user: dict = Depends(get_current_user),
):
    db = get_db()
    doc = await db.contacts.find_one(
        {"_id": contact_id, "organization_id": user["organization_id"]}
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Contact not found.")

    updates: dict = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.whatsapp_number is not None:
        try:
            number = validate_whatsapp_number(payload.whatsapp_number)
        except ContactValidationError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if number != doc.get("whatsapp_number"):
            clash = await db.contacts.find_one({
                "organization_id": user["organization_id"],
                "whatsapp_number": number,
                "_id": {"$ne": contact_id},
            })
            if clash:
                raise HTTPException(status_code=409, detail="Another contact already uses that number.")
        updates["whatsapp_number"] = number
    if payload.email is not None:
        updates["email"] = payload.email
    if payload.tags is not None:
        updates["tags"] = payload.tags
    if payload.opt_in_status is not None:
        updates["opt_in_status"] = payload.opt_in_status
    if payload.opt_in_source is not None:
        updates["opt_in_source"] = payload.opt_in_source
    if payload.opt_in_date is not None:
        updates["opt_in_date"] = payload.opt_in_date
    if payload.notes is not None:
        updates["notes"] = payload.notes
    updates["updated_at"] = now_iso()

    await db.contacts.update_one({"_id": contact_id}, {"$set": updates})
    doc = await db.contacts.find_one({"_id": contact_id})
    return {"contact": _public(doc)}


@router.delete("/{contact_id}")
async def delete_contact(contact_id: str, user: dict = Depends(get_current_user)):
    db = get_db()
    res = await db.contacts.delete_one(
        {"_id": contact_id, "organization_id": user["organization_id"]}
    )
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Contact not found.")
    # Cascade: delete conversations + messages for this contact
    convs = await db.conversations.find(
        {"organization_id": user["organization_id"], "contact_id": contact_id}
    ).to_list(length=100)
    conv_ids = [c["_id"] for c in convs]
    if conv_ids:
        await db.messages.delete_many(
            {"organization_id": user["organization_id"], "conversation_id": {"$in": conv_ids}}
        )
        await db.conversations.delete_many({"_id": {"$in": conv_ids}})
    return {"ok": True}
