# Phase 03 — Transactional booking, patient lookup and SMS outbox

**SRS references:** FR-2.1–2.10, FR-5.1–5.3, FR-7.1; NFR-4,7,12

## Instructions

Implement authoritative availability using schedules, leaves, capacity, Asia/Dhaka time and fees; validated patient name/age or DOB/phone; generate RH display code; shared phone supports multiple patients, never disclose existing records based only on caller ID. Implement provisional holds with explicit expiry and approved reclaim/number reuse policy; read back patient, doctor, date, arrival, fee and tentative serial; confirm only unambiguous caller consent. Use PostgreSQL locks and unique constraints, per-turn/request idempotency, atomic hold confirmation + booking + outbox; never persist a confirmed appointment before consent. Add manual front-desk booking/status/edit/cancel/reorder service sharing same queue, with audit and no duplicate numbers; define safe reordering policy. Build local Valkey/Celery worker if useful and fake SMS gateway with Unicode templates, simulated sent/delivered/failed statuses, delivery callback, retry/backoff/deduplication. Add request/escalation state with handler and timestamp. No actual SMS or network carrier. Should features (multi-patient, check/reschedule/cancel) only after core gate and identity rules.

## Acceptance gate

Test PostgreSQL concurrent reservations and confirms (20 contenders, last-slot competition), no oversell, exact uniqueness, hold expiry/cancel reclaim policy, duplicate requests/webhook, rollback, stale availability, same phone multiple patients, tenant isolation, manual vs AI competition, patient identity protection. Simulated SMS queued once after commit and processed within 60 seconds in controlled test. Explicit yes/no/ambiguous and negation cases. Report measured times and failures.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
