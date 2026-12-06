# Phase 09 — Optional enhancements after prototype and release gates

**SRS references:** SRS Should/Could: FR-1.9,2.2,2.7,2.8,2.10,3.5,4.6,5.4,6.6,7.4,7.5; §4.5

## Instructions

Do not extend scope until user approves a specific enhancement. First assess which Should/Could features already exist and prioritize based on verified feedback. Candidates: hospital-approved non-diagnostic symptom-to-department mapping; multi-patient bookings; verified check/reschedule/cancel; live transfer; real-time escalation and simulated notifications; reports/export; configurable agent voice and hours; audit and full Bangla UI; HMS webhooks/CSV import with idempotency, signature validation and conflict policy; morning reminders (mock only unless separately approved). Keep payments, EMR, diagnosis and outbound campaigns out of v1. Preserve current free mode and avoid expensive or external operations. Implement only selected feature with clear acceptance tests and migration strategy.

## Acceptance gate

Selected feature passes regression, authorization, tenant and concurrency tests as relevant; no newly enabled paid or external service without consent. Update traceability and docs; list deferred features and approval needed for each.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
