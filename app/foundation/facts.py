"""Deterministic lookups of configured tenant facts."""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app.bangla import normalize_digits
from app.foundation import schema_v1 as s

DHAKA = ZoneInfo("Asia/Dhaka")
HOSPITAL_FIELDS = {
    "ঠিকানা": s.hospitals.c.address,
    "হাসপাতালের ঠিকানা": s.hospitals.c.address,
    "সময়সূচি": s.hospitals.c.working_hours,
}


def phrase(value):
    return " ".join(normalize_digits(value).casefold().rstrip("?।.").split())


def configured_reply(connection, tenant, value):
    query = phrase(value)
    field = HOSPITAL_FIELDS.get(query)
    if field is not None:
        return connection.scalar(select(field).where(s.hospitals.c.id == tenant)) or "এই তথ্যটি আমার কাছে নেই।"
    if query.startswith("প্যাকেজ "):
        today = datetime.now(DHAKA).date()
        rows = connection.execute(select(s.packages).where(
            s.packages.c.hospital_id == tenant,
            or_(s.packages.c.valid_from.is_(None), s.packages.c.valid_from <= today),
            or_(s.packages.c.valid_until.is_(None), s.packages.c.valid_until >= today),
        )).mappings()
        matches = [row for row in rows if phrase(row["name"]) == query.removeprefix("প্যাকেজ ")]
        if len(matches) == 1:
            package = matches[0]
            return f"{package['name']}: {', '.join(package['tests'])}। মূল্য {package['price']} টাকা।"
        return "এই প্যাকেজের তথ্যটি আমার কাছে নেই।"
    rows = connection.execute(select(s.faqs.c.question, s.faqs.c.answer).where(s.faqs.c.hospital_id == tenant))
    matches = [row.answer for row in rows if phrase(row.question) == query]
    return matches[0] if len(matches) == 1 else None
