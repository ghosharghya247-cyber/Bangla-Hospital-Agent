# Phase 08 — Paid/hosted pilot and production — locked until user approval

**SRS references:** SRS §§2.4–2.6,4,5,7,8; all Must FR/NFR

## Instructions

STOP unless user explicitly authorizes paid/hosted implementation after free prototype review. Without authorization, produce only a migration checklist and no external actions. With separate approval, verify current Bangla vendor models/regions, quotas, data terms, licenses, current costs and BTRC-authorized SIP/SMS provider and sender ID. Obtain hospital/legal approval for consent/retention/data regions and HMS/source of truth; no actual patient data without approval. Implement interchangeable hosted adapters without changing business logic, approved secrets/config, staged deployment, isolated private data storage, managed DB/cache as needed, redundant SIP/fallback independent of app, TLS, RBAC/RLS, audit, backup/restore, monitoring and budgets. Use synthetic staging data first. Explicit approvals required for accounts, provisioning, charges, credentials, production traffic and real SMS. Validate carrier audio, DLR, failover, 20/500 concurrency under approved load, 1.5 s p90 and 99.9%/99.5% availability measurement windows.

## Acceptance gate

Provide procurement/approval checklist and cost model; if authorized, verify staging integrations, privacy/security signoff, performance/capacity, recovery, delivery and clinical-safety gates. No claim of uptime without observation, no live deployment until separate explicit approval and pilot acceptance.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
