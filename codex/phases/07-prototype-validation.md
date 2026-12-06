# Phase 07 — Synthetic local pilot and decision gate

**SRS references:** SRS §7 acceptance criteria; §8 open issues; NFR-1–13

## Instructions

Run an internal mock hospital pilot only using fabricated data and local SIP; do not recruit actual patients or expose the service. Build repeatable test scenarios for all Must acceptance criteria: confirmed booking, no capacity, concurrent serials, escalating complaint, call recording/transcript/status, search, configuration changes next call, role/tenant isolation, advice refusal, fallback. Add Bengali utterances across accents, names, mixed English, numbers, noisy 8 kHz audio; human review intelligibility/accuracy with explicit sample counts. Measure booking completion, confirmed detail accuracy, p90 response, max sustainable calls, false confirmations, safety failures and SMS simulation time. Run local load/stress at available capacity; SRS 20/500 calls and uptime are not proven by a small PC. Produce QA report with exact denominators, limitations and release-blocking defects, and a go/no-go recommendation for paid evaluation.

## Acceptance gate

All local release-blocking safety, duplicate, tenant and core functional tests pass or explicit no-go. Evidence for each SRS Must, with untested/failed items marked. Provide measured vs target matrix including NFRs; human review results only if actually obtained. End with user approval gate; no hosted work yet.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
