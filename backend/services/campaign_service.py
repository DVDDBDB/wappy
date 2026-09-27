"""Campaign validation rules. UI wiring comes in a later phase."""
from typing import Iterable, List

MAX_RECIPIENTS = 10


class CampaignValidationError(Exception):
    pass


async def validate_recipients(db, organization_id: str, contact_ids: Iterable[str]) -> List[dict]:
    ids = list(contact_ids)
    if len(ids) > MAX_RECIPIENTS:
        raise CampaignValidationError(
            f"Campaigns are limited to {MAX_RECIPIENTS} recipients in this phase."
        )
    contacts = await db.contacts.find(
        {"organization_id": organization_id, "_id": {"$in": ids}}
    ).to_list(length=MAX_RECIPIENTS + 1)
    found_ids = {c["_id"] for c in contacts}
    missing = [i for i in ids if i not in found_ids]
    if missing:
        raise CampaignValidationError(f"Unknown contacts: {missing}")
    not_opted_in = [c for c in contacts if c.get("opt_in_status") != "active"]
    if not_opted_in:
        raise CampaignValidationError(
            "All campaign recipients must have opt_in_status = active."
        )
    return contacts


async def validate_template(db, organization_id: str, template_name: str, language: str) -> dict:
    tmpl = await db.whatsapp_templates.find_one(
        {"organization_id": organization_id, "name": template_name, "language": language}
    )
    if not tmpl:
        raise CampaignValidationError("Template not found — sync templates first.")
    if tmpl.get("status") != "APPROVED":
        raise CampaignValidationError("Only APPROVED templates may be used in campaigns.")
    return tmpl


async def validate_campaign(
    db,
    organization_id: str,
    contact_ids: Iterable[str],
    template_name: str,
    language: str,
) -> dict:
    """Composite guard. Returns dict {contacts, template}. Raises on failure."""
    contacts = await validate_recipients(db, organization_id, contact_ids)
    template = await validate_template(db, organization_id, template_name, language)
    return {"contacts": contacts, "template": template}
