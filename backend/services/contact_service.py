"""Contact helpers — validation, normalization, CSV parsing."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Iterable

from services.whatsapp_service import normalize_phone_number


class ContactValidationError(Exception):
    pass


def validate_whatsapp_number(raw: str) -> str:
    """Normalize + basic validation. Returns digits-only number, raises on invalid."""
    normalized = normalize_phone_number(raw or "")
    if len(normalized) < 8 or len(normalized) > 15:
        raise ContactValidationError(
            "WhatsApp number must be a valid international number (country code + subscriber)."
        )
    return normalized


def parse_tags(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(t).strip() for t in raw if str(t).strip()]
    if isinstance(raw, str):
        return [t.strip() for t in raw.split(",") if t.strip()]
    return []


CSV_HEADERS = [
    "name",
    "whatsapp_number",
    "email",
    "tags",
    "opt_in_status",
    "opt_in_source",
    "notes",
]


def contacts_to_csv(contacts: Iterable[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_HEADERS)
    writer.writeheader()
    for c in contacts:
        writer.writerow({
            "name": c.get("name", ""),
            "whatsapp_number": c.get("whatsapp_number", ""),
            "email": c.get("email", "") or "",
            "tags": ",".join(c.get("tags", []) or []),
            "opt_in_status": c.get("opt_in_status", "inactive"),
            "opt_in_source": c.get("opt_in_source", "") or "",
            "notes": c.get("notes", "") or "",
        })
    return buf.getvalue()


def parse_csv_rows(content: bytes) -> list[dict]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return list(reader)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
