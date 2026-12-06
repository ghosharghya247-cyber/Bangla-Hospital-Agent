# Phase 05 — React staff dashboard and administration

**SRS references:** FR-3.2–3.5, FR-4.1–4.7, FR-5.1–5.4, FR-6.1–6.6, FR-7.1–7.5; §4.1; NFR-5–10

## Instructions

Create React + TypeScript + Vite + Tailwind dashboard using existing authenticated REST API, replacing the preview only after feature parity. Implement Overview cards/date range, open-escalation banner, requests unread count, paginated newest-first call history/search/status/date filters, call detail with protected audio player, timestamped Bangla transcript, outcome/summary/link and mark handled actor/time. Implement shared serial queue and status/manual operations, request assignment/notes/closure, reports/export if time, doctors/departments/schedules/leave/fees/packages/hospital FAQ CRUD, team role management and SMS log with fake delivery/retry. Show line health from measured local heartbeat (never static LIVE). Use English labels/Bangla data, DD/MM/YYYY, Asia/Dhaka and BDT, responsive accessible tables. Enforce authorization server-side, no cross-tenant cache leakage, prevent XSS, no secrets in frontend. Add Playwright tests and API filter tests; seed large synthetic data for performance.

## Acceptance gate

Typecheck/lint/build pass; Playwright staff/admin workflows pass; tenant and role denial tested; setup changes affect next call without redeploy; mark handled decrements banner and unread counts correctly; recording authorization and XSS tests. Benchmark call list with 100k synthetic rows; report target <2 s separately from results. Mock SMS only.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
