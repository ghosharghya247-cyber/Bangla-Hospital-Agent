# Phase 00 — Requirements and preparation

**SRS references:** SRS §§1–8; all FR/NFR traceability

## Instructions

Read the SRS and original roadmap end to end. Reconcile the latest free-first scope with the starter. Inventory actual implemented vs planned behavior; list each Must/Should/Could and proposed acceptance evidence. Verify Python environment, dependency installation, SQLite quickstart, Docker Compose configuration and PostgreSQL connectivity where available. Add a small CI job for offline unit tests and a PostgreSQL integration job; no CI service setup or push without approval. Create a decision register for hold expiry/reuse, caller identity, emergency wording, consent, callback windows, line mapping, voice quality, and source of truth. Preserve user changes. Do not start full voice integration.

## Acceptance gate

Run baseline tests; start server and exercise documented seven-turn demo; inspect OpenAPI; record exact outcomes and Docker/PostgreSQL availability. Provide traceability matrix with uncovered Must items and prioritized backlog. If PostgreSQL cannot run, mark the gate conditional and give exact commands. No claim of phase completion without recorded evidence.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
