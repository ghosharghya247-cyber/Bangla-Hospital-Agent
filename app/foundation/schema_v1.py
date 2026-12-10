"""Frozen Phase 02 schema used by migration 0001."""
from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column as C, Date, DateTime, ForeignKey,
    ForeignKeyConstraint, Index, Integer, MetaData, String, Table, Text, Time,
    UniqueConstraint, false, func, text, true,
)

metadata = MetaData()


def entity(name, *fields, root=False):
    key = [] if root else [C("hospital_id", String, ForeignKey("hospitals.id"), primary_key=True)]
    return Table(
        name, metadata, *key, C("id", String, primary_key=True),
        C("created_utc", DateTime(timezone=True), nullable=False, server_default=func.now()),
        C("updated_utc", DateTime(timezone=True), nullable=False, server_default=func.now()),
        *fields,
    )


def link(field, table):
    return ForeignKeyConstraint(["hospital_id", field], [f"{table}.hospital_id", f"{table}.id"])


hospitals = entity(
    "hospitals", C("name", String, nullable=False), C("greeting", Text, nullable=False),
    C("emergency", Text, nullable=False), C("address", Text), C("emergency_number", String),
    C("voice", String), C("working_hours", Text), C("fallback_number", String),
    C("next_patient_code", Integer, nullable=False, server_default=text("1")), root=True,
)
lines = entity(
    "agent_lines", C("number", String, nullable=False, unique=True),
    C("active", Boolean, nullable=False, server_default=true()),
)
users = entity(
    "users", C("subject", String, nullable=False, unique=True), C("name", String, nullable=False),
    C("email", String, nullable=False), C("role", String, nullable=False),
    C("active", Boolean, nullable=False, server_default=true()), C("last_login", DateTime(timezone=True)),
    UniqueConstraint("hospital_id", "email"), CheckConstraint("role in ('hospital-admin','front-desk')"),
)
departments = entity(
    "departments", C("name_bn", String, nullable=False), C("name_en", String),
    C("description", Text), C("keywords", JSON), UniqueConstraint("hospital_id", "name_bn"),
)
doctors = entity(
    "doctors", C("name", String, nullable=False), C("name_en", String), C("degrees", Text),
    C("department_id", String, nullable=False), C("fee", Integer, nullable=False),
    C("serial_limit", Integer, nullable=False), C("active", Boolean, nullable=False, server_default=true()),
    link("department_id", "departments"), CheckConstraint("fee >= 0"), CheckConstraint("serial_limit > 0"),
)
schedules = entity(
    "weekly_schedules", C("doctor_id", String, nullable=False), C("weekday", Integer, nullable=False),
    C("starts_at", Time, nullable=False), C("ends_at", Time, nullable=False),
    C("capacity", Integer, nullable=False), link("doctor_id", "doctors"),
    CheckConstraint("weekday between 0 and 6"), CheckConstraint("starts_at < ends_at"),
    CheckConstraint("capacity > 0"), UniqueConstraint("hospital_id", "doctor_id", "weekday", "starts_at"),
)
leaves = entity(
    "doctor_leaves", C("doctor_id", String, nullable=False), C("day", String(10), nullable=False),
    C("note", Text), link("doctor_id", "doctors"), UniqueConstraint("hospital_id", "doctor_id", "day"),
)
sessions = entity(
    "sessions", C("doctor_id", String, nullable=False), C("date", String(10), nullable=False),
    C("arrival", String(5), nullable=False), C("capacity", Integer, nullable=False),
    C("next_serial", Integer, nullable=False, server_default=text("1")),
    link("doctor_id", "doctors"), CheckConstraint("capacity > 0"),
    UniqueConstraint("hospital_id", "doctor_id", "date", "arrival"),
)
packages = entity(
    "packages", C("name", String, nullable=False), C("tests", JSON, nullable=False),
    C("price", Integer, nullable=False), C("valid_from", Date), C("valid_until", Date),
    CheckConstraint("price >= 0"), CheckConstraint("valid_from <= valid_until"),
)
faqs = entity(
    "hospital_faqs", C("question", Text, nullable=False), C("answer", Text, nullable=False),
    C("category", String, nullable=False),
)
patients = entity(
    "patients", C("patient_code", String(9), nullable=False), C("name", String, nullable=False),
    C("name_en", String), C("age", Integer), C("dob", Date), C("gender", String),
    C("phone", String, nullable=False), UniqueConstraint("hospital_id", "patient_code"),
)
calls = entity(
    "calls", C("line_id", String), C("patient_id", String), C("caller_number", String),
    C("outcome", String, nullable=False), C("stage", String, nullable=False),
    C("context", Text, nullable=False), C("created_at", Integer, nullable=False),
    C("handled", Boolean, nullable=False, server_default=false()), C("reason", String),
    C("intent", String), C("ended_utc", DateTime(timezone=True)),
    C("duration_seconds", Integer), C("handled_by", String), C("handled_at", DateTime(timezone=True)),
    C("summary", Text), link("line_id", "agent_lines"), link("patient_id", "patients"),
    link("handled_by", "users"),
)
turns = entity(
    "turns", C("call_id", String, nullable=False), C("seq", Integer, nullable=False),
    C("speaker", String, nullable=False), C("text", Text, nullable=False), C("at", Integer, nullable=False),
    C("offset_ms", Integer), link("call_id", "calls"), UniqueConstraint("hospital_id", "call_id", "seq"),
)
recordings = entity(
    "recordings", C("call_id", String, nullable=False), C("track", String, nullable=False),
    C("storage_key", String, nullable=False), C("content_type", String, nullable=False),
    C("duration_ms", Integer), link("call_id", "calls"),
    UniqueConstraint("hospital_id", "storage_key"), UniqueConstraint("hospital_id", "call_id", "track"),
)
holds = entity(
    "holds", C("session_id", String, nullable=False), C("call_id", String, nullable=False),
    C("serial", Integer, nullable=False), C("name", String, nullable=False), C("age", Integer, nullable=False),
    C("phone", String, nullable=False), C("expires_at", Integer, nullable=False), C("state", String, nullable=False),
    link("session_id", "sessions"), link("call_id", "calls"), UniqueConstraint("hospital_id", "session_id", "serial"),
)
bookings = entity(
    "bookings", C("session_id", String, nullable=False), C("call_id", String),
    C("patient_id", String, nullable=False), C("serial", Integer, nullable=False),
    C("status", String, nullable=False), C("source", String, nullable=False, server_default="AI"),
    C("created_by", String), link("session_id", "sessions"), link("call_id", "calls"),
    link("patient_id", "patients"), link("created_by", "users"),
    UniqueConstraint("hospital_id", "session_id", "serial"), UniqueConstraint("hospital_id", "call_id"),
)
requests = entity(
    "requests", C("call_id", String, nullable=False), C("type", String, nullable=False),
    C("description", Text), C("status", String, nullable=False), C("assignee", String), C("notes", Text),
    link("call_id", "calls"), link("assignee", "users"),
)
sms = entity(
    "sms", C("booking_id", String), C("call_id", String), C("recipient", String, nullable=False),
    C("text", Text, nullable=False), C("status", String, nullable=False),
    C("template", String), C("provider_id", String), C("sent_at", DateTime(timezone=True)),
    link("booking_id", "bookings"), link("call_id", "calls"), UniqueConstraint("hospital_id", "booking_id"),
)
outbox = entity(
    "outbox", C("sms_id", String, nullable=False), C("state", String, nullable=False),
    C("available_at", DateTime(timezone=True), nullable=False), C("attempts", Integer, nullable=False),
    link("sms_id", "sms"), UniqueConstraint("hospital_id", "sms_id"),
)
audit = entity(
    "audit_log", C("actor_id", String), C("action", String, nullable=False),
    C("entity", String, nullable=False), C("entity_id", String, nullable=False),
    C("before", JSON), C("after", JSON), link("actor_id", "users"),
)
Index("ix_calls_tenant_time", calls.c.hospital_id, calls.c.created_at)
Index("ix_sessions_tenant_date", sessions.c.hospital_id, sessions.c.date)
Index("ix_patients_tenant_phone", patients.c.hospital_id, patients.c.phone)
Index("ix_requests_tenant_status", requests.c.hospital_id, requests.c.status)
Index("ix_outbox_tenant_ready", outbox.c.hospital_id, outbox.c.state, outbox.c.available_at)
