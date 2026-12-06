# Phase 06 — Full local integration and hosted migration preparation (free gate)

**SRS references:** All Must FR; §4 interfaces; NFR-1–13

## Instructions

Do not activate hosted services. Integrate the free stack end-to-end on Ubuntu/Compose: PostgreSQL, local identity, workers, adapters, voice/SIP test gateway, dashboard, private storage. Add repeatable scripts for setup, smoke and cleanup, health probes, structured redacted traces, per-call component timings, metrics and alerts, retry/circuit breakers, local backup/restore and retention simulation. Test simulated SMS DLR and staff fallback. Create a provider capability matrix and migration interface contracts for future Google STT/Gemini/TTS or Azure, cloud storage, database and local licensed carrier; do not use live SDK credentials or create accounts. Keep paid work as an explicit separate decision. Resolve cross-phase defects before proceeding.

## Acceptance gate

Fresh local install reproducible, all core tests and end-to-end synthetic call pass; backup restored to disposable DB; outage tests for model, DB, SIP media and worker; confirm no real patient data/no paid requests; list all remaining SRS Must and NFR failures. If free local voice quality insufficient, report evidence and alternatives; do not auto-upgrade.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
