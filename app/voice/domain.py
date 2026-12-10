"""Tenant-bound call lifecycle around the existing booking state machine."""
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, update

from app import db as legacy
from app.dialogue import log, start, step
from app.foundation import schema_v1 as s
from app.intent import RuleIntent, safety_reason
from app.providers.local import ProviderUnavailable


class VoiceDialogue:
    def __init__(self, db, tenant, line_id, *, classifier=None, storage=s):
        self.db = db
        self.tenant = tenant
        self.line_id = line_id
        self.classifier = classifier
        self.storage = storage

    def call_scope(self, cid):
        calls = self.storage.calls
        scope = (calls.c.hospital_id == self.tenant, calls.c.id == cid)
        return scope + (calls.c.line_id == self.line_id,) if self.storage is s else scope

    def open(self, cid):
        with self.db.transaction(self.tenant) as c:
            if self.storage is legacy:
                return start(c, self.tenant, call_id=cid, voice=True, record_audio=False)
            active = c.scalar(select(s.lines.c.id).where(
                s.lines.c.hospital_id == self.tenant, s.lines.c.id == self.line_id, s.lines.c.active.is_(True),
            ))
            if active is None:
                raise LookupError("Inactive voice line")
            return start(c, self.tenant, storage=s, line_id=self.line_id, call_id=cid, voice=True)

    def turn(self, cid, value, offset_ms, *, caller_offset_ms, confirm_key=False):
        calls = self.storage.calls
        intent = RuleIntent().classify(value)
        if self.classifier and value.strip() and safety_reason(value) is None:
            with self.db.transaction(self.tenant) as c:
                first_turn = c.scalar(select(calls.c.stage).where(*self.call_scope(cid))) == "intent"
            if first_turn:
                try:
                    intent = self.classifier.classify(value)
                except ProviderUnavailable:
                    pass
        with self.db.transaction(self.tenant) as c:
            row = c.execute(select(calls.c.stage).where(*self.call_scope(cid)).with_for_update()).one_or_none()
            if row is None:
                raise LookupError("Call unavailable")
            if confirm_key and (row.stage != "confirm" or value not in {"হ্যাঁ", "না"}):
                raise ValueError("Keypad confirmation outside read-back")
            intent = intent if row.stage == "intent" else "unknown"
            result = step(c, self.tenant, cid, value, intent, storage=self.storage, offset_ms=offset_ms,
                          caller_offset_ms=caller_offset_ms, voice=True, from_audio=not confirm_key)
            if result["outcome"] == "ESCALATED":
                reason = c.scalar(select(calls.c.reason).where(*self.call_scope(cid)))
                result["transfer"] = reason in {"human or complaint", "request", "uncertain"}
                if result["transfer"] and self.storage is s:
                    self.request(c, cid, reason)
            return result

    def request(self, connection, cid, reason):
        connection.execute(s.requests.insert().values(
            id=str(uuid4()), hospital_id=self.tenant, call_id=cid, type=reason, status="Open",
        ))

    def close(self, cid, reason, offset_ms):
        calls, holds = self.storage.calls, self.storage.holds
        with self.db.transaction(self.tenant) as c:
            row = c.execute(select(calls.c.outcome).where(*self.call_scope(cid)).with_for_update()).one_or_none()
            if row is None:
                return
            c.execute(update(holds).where(
                holds.c.hospital_id == self.tenant, holds.c.call_id == cid, holds.c.state == "held",
            ).values(state="cancelled"))
            outcome = row.outcome
            values = {}
            if outcome == "OPEN":
                outcome = "DISCONNECTED" if reason == "disconnect" else "ESCALATED"
                values.update(outcome=outcome, reason=reason, stage="done", context="{}")
                if outcome == "ESCALATED" and self.storage is s:
                    self.request(c, cid, reason)
                log(c, self.tenant, cid, "agent", "কল শেষ। অসম্পূর্ণ বুকিং সংরক্ষিত হয়নি।",
                    storage=self.storage, offset_ms=offset_ms)
            if self.storage is s:
                values.update(ended_utc=datetime.now(UTC), duration_seconds=offset_ms // 1000, summary={
                    "BOOKED": "Synthetic booking confirmed.",
                    "COMPLETE": "Call completed.",
                    "ESCALATED": "Call flagged for local staff review.",
                    "DISCONNECTED": "Caller disconnected before completion.",
                }.get(outcome, "Call ended."))
            if values:
                c.execute(update(calls).where(*self.call_scope(cid)).values(**values))

    def save_recording(self, cid, recording, root: Path):
        saved = recording.save(root, self.tenant, cid)
        if saved is None:
            return
        key, duration = saved
        try:
            with self.db.transaction(self.tenant) as c:
                c.execute(s.recordings.insert().values(
                    hospital_id=self.tenant, id=str(uuid4()), call_id=cid, track="stereo",
                    storage_key=key, content_type="audio/wav", duration_ms=duration,
                ))
        except Exception:
            (root / self.tenant / key).unlink(missing_ok=True)
            raise
