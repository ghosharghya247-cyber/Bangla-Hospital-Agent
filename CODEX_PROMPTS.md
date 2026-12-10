# Codex prompts — free-first implementation

Use one prompt at a time in this repository. Phases 00 and 01 have been run; Phase 01 remains conditional, not accepted. The current host is Ubuntu/Linux with a reported 16 GB RAM and RTX 4070 SUPER (12 GB VRAM). The GPU was visible on PCI, but `nvidia-smi` failed in the audit environment; host driver and CUDA inference must be verified. Mac benchmark results are historical, not measurements on this PC. The prototype is incomplete. Phase 06 is local integration, Phase 07 is synthetic validation, Phase 08 is locked pending explicit approval, and Phase 09 is optional.

Recommended next: run the **Phase 01 Linux/NVIDIA follow-up** below. Review the evidence before choosing Phase 02. Explicitly choosing Phase 02 authorizes that phase only; it does not close the speech gate. Each prompt is copyable.

Recommended: start a new Codex coding session per phase, give it the matching prompt, review the diff and test evidence, and approve continuation manually.

## Phase 00 — Requirements and preparation

```text
Implement Phase 00 — Requirements and preparation.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/00-foundation-review.md` as the detailed phase specification. SRS references: SRS §§1–8; all FR/NFR traceability.

Task: Read the SRS and original roadmap end to end. Reconcile the latest free-first scope with the starter. Inventory actual implemented vs planned behavior; list each Must/Should/Could and proposed acceptance evidence. Verify Python environment, dependency installation, SQLite quickstart, Docker Compose configuration and PostgreSQL connectivity where available. Add a small CI job for offline unit tests and a PostgreSQL integration job; no CI service setup or push without approval. Create a decision register for hold expiry/reuse, caller identity, emergency wording, consent, callback windows, line mapping, voice quality, and source of truth. Preserve user changes. Do not start full voice integration.

Acceptance gate: Run baseline tests; start server and exercise documented seven-turn demo; inspect OpenAPI; record exact outcomes and Docker/PostgreSQL availability. Provide traceability matrix with uncovered Must items and prioritized backlog. If PostgreSQL cannot run, mark the gate conditional and give exact commands. No claim of phase completion without recorded evidence.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 01 — Free local AI and audio feasibility

```text
Implement Phase 01 — Free local AI and audio feasibility.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/01-speech-feasibility.md` as the detailed phase specification. SRS references: FR-1.3, FR-1.4, FR-1.8; §4.3–4.4; NFR-1,4,9,11,12.

Task: Isolate local provider adapters and add typed configurations, timeouts, optional dependency checks and synthetic fixtures. Benchmark multilingual faster-whisper small on CPU then CUDA if available, Qwen3 4B via local Ollama then 8B only if resources permit, and eSpeak NG Bengali. Implement Bangla digit/number/date normalization and conservative confirmation recognition (negated or mixed phrases must not confirm). Add reproducible evaluation script with consent-free synthetic WAV fixtures, code switching, doctor names, accents as available, noisy 8 kHz phone audio, silence and emergency/out-of-domain cases. Evaluate exact entity accuracy, WER/CER, classification, p50/p90 latency and peak VRAM; TTS intelligibility/naturalness requires human assessment. Keep no-API mock default. Record model/weight licenses and hardware. Do not install OS packages or download large models without permission; give commands if unavailable.

Acceptance gate: Offline unit tests pass; audio upload works on enabled local setup; no external AI traffic; publish measured metrics and unmeasured gaps separately. At least test Bengali digits, explicit yes/no, uncertainty and timeout paths. 1.5 s p90 and 90%/99% SRS targets are later gates, not assumed. If model or GPU unavailable, report blocker rather than fabricate output.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 01 Linux/NVIDIA follow-up — speech feasibility and sanity check

```text
Continue Phase 01 only on the current Ubuntu/Linux PC; do not redo or claim earlier work as newly measured. Read AGENTS.md, Agent.md, docs/SRS.pdf, docs/ROADMAP.md, docs/PROTOTYPE_SCOPE.md, docs/BUILD_LOG.md, docs/voice-benchmark.md and codex/phases/01-speech-feasibility.md. Inspect git status and preserve user changes. Previous Phase 01 was run on a Mac and remains conditional: Whisper missed booking input and IndicConformer missed all critical fields in a small single-voice test. The reported PC has 16 GB RAM and RTX 4070 SUPER 12 GB; PCI detection is not proof of driver or CUDA operation.

Check the local Python environment, optional packages, model files, espeak-ng, Docker/Compose, nvidia-smi and available CUDA inference without downloading, installing, modifying drivers or starting external services. If nvidia-smi fails inside the execution environment, distinguish that observation from a host failure and provide commands to run in a normal terminal. Run the offline test suite and text smoke test; investigate a hang with bounded diagnostics and record any blocker rather than report a pass. Keep synthetic data, mock providers and loopback defaults. Request explicit authorization before privileged commands, system software, large model downloads, accounts, paid services, commits or pushes. Do not upload call content or use real patients, public SIP or SMS.

With already provisioned dependencies and models, compare Whisper CPU/int8 and CUDA float16 (or int8_float16 if supported) on identical clean and noisy clips, plus benchmark-only IndicConformer if installed. Record input/model hashes, versions and licenses, sample counts, missing cases, WER/CER, exact doctor/date/name/phone fields, yes/no false affirmatives, cold p50/p90 and device-wide baseline/peak VRAM. Include multiple independently synthesized intelligible Bangla voices when locally available; the existing eSpeak-only fixtures cannot establish native-caller performance. Benchmark Qwen3 4B separately only if already installed and daemon is local/cloud-disabled; 8B only after memory review and separate authorization for any download. Preserve deterministic rules as default unless evidence supports change. Assess Bangla TTS with native listeners; do not claim listening results not obtained. If dependencies, CUDA or models are absent, give exact setup and rerun commands and report blocked stages; do not fabricate results.

The current Whisper implementation loads a model in a killable subprocess per upload. Measure this before proposing a bounded persistent-worker experiment; preserve hard deadlines, isolation and cleanup in any subsequent implementation. Do not assert the 1.5-second p90 or concurrent-call capacity without end-to-end measurements. Confirm audio upload booking intent on synthetic input and typed affirmative confirmation if the local providers are available. Do not integrate IndicConformer or start Phase 02 unless separately requested. Update docs/BUILD_LOG.md with evidence and limitations and docs/PROTOTYPE_SCOPE.md only if behavior changes. Return exact commands, results, blockers and a conditional/pass gate assessment, then stop for review.
```

## Phase 02 — Repository, schema, identity and tenant isolation

```text
Implement Phase 02 — Repository, schema, identity and tenant isolation.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/02-project-foundation.md` as the detailed phase specification. SRS references: FR-6.1–6.5, FR-7.2–7.3; NFR-6,7,9,12,13; SRS §6.

Check and report the existing Phase 01 conditional voice gate and any unavailable PostgreSQL prerequisites. This phase may proceed independently when explicitly requested; do not treat it as approval of the voice gate or future phases. Preserve the existing synthetic demo and use migrations rather than destructive replacement.

Task: Evolve the prototype into a modular monolith with FastAPI domain modules, SQLAlchemy and Alembic migrations. Model all SRS entities: hospital/line, users/roles, departments, doctors, weekly schedules/leaves, concrete sessions, packages, FAQs, patients, calls/turns/recording metadata, holds/serials, requests, SMS/outbox, audit. Use composite tenant foreign keys, uniqueness and indexes, UTC timestamps with Dhaka display, patient codes scoped per tenant. Add local Keycloak via Compose (or equivalent approved OSS identity) with email/password, OTP capability and idle session policy. Validate issuer/audience/signature and roles; remove header-based access except explicit isolated test fixtures. Establish PostgreSQL RLS with non-owner application role, transaction-local tenant context and pool reset. Resolve call tenant from trusted line mapping, not client/model. Add configuration CRUD and safe synthetic seed. Plan migration from starter SQLite data without preserving fake data unless user requests it.

Acceptance gate: Migrations upgrade/downgrade on throwaway PostgreSQL; two tenants seeded; authenticated role tests, direct SQL/RLS tests, forged token/header rejection and cross-tenant relation/media denial. Front-desk cannot administer setup/team. Local mock path remains runnable. Run PostgreSQL integration suite; no claim if DB not available.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 03 — Transactional booking, patient lookup and SMS outbox

```text
Implement Phase 03 — Transactional booking, patient lookup and SMS outbox.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/03-booking-engine.md` as the detailed phase specification. SRS references: FR-2.1–2.10, FR-5.1–5.3, FR-7.1; NFR-4,7,12.

Task: Implement authoritative availability using schedules, leaves, capacity, Asia/Dhaka time and fees; validated patient name/age or DOB/phone; generate RH display code; shared phone supports multiple patients, never disclose existing records based only on caller ID. Implement provisional holds with explicit expiry and approved reclaim/number reuse policy; read back patient, doctor, date, arrival, fee and tentative serial; confirm only unambiguous caller consent. Use PostgreSQL locks and unique constraints, per-turn/request idempotency, atomic hold confirmation + booking + outbox; never persist a confirmed appointment before consent. Add manual front-desk booking/status/edit/cancel/reorder service sharing same queue, with audit and no duplicate numbers; define safe reordering policy. Build local Valkey/Celery worker if useful and fake SMS gateway with Unicode templates, simulated sent/delivered/failed statuses, delivery callback, retry/backoff/deduplication. Add request/escalation state with handler and timestamp. No actual SMS or network carrier. Should features (multi-patient, check/reschedule/cancel) only after core gate and identity rules.

Acceptance gate: Test PostgreSQL concurrent reservations and confirms (20 contenders, last-slot competition), no oversell, exact uniqueness, hold expiry/cancel reclaim policy, duplicate requests/webhook, rollback, stale availability, same phone multiple patients, tenant isolation, manual vs AI competition, patient identity protection. Simulated SMS queued once after commit and processed within 60 seconds in controlled test. Explicit yes/no/ambiguous and negation cases. Report measured times and failures.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 04 — Real-time Bangla voice and local SIP

```text
Implement Phase 04 — Real-time Bangla voice and local SIP.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/04-voice-agent.md` as the detailed phase specification. SRS references: FR-1.1–1.10, FR-2.1–2.9, FR-3.1–3.6; §4.2,4.4; NFR-1–4,8,11.

Review the Phase 01 gate first. Choose local STT/TTS based on recorded Bangla critical-field accuracy, intelligibility, licenses and actual Linux GPU measurements; do not assume faster-whisper or a larger model meets the gate. IndicConformer is benchmark-only unless explicitly integrated and tested. Measure combined GPU memory, latency and bounded worker recovery; do not assume this PC meets SRS concurrency. If recognition or required prior booking/security gates remain unmet, document the blocker and keep the affected end-to-end gate open.

Task: Implement async per-call session orchestration, bounded audio buffers, G.711/PCM16 conversion, VAD/endpointer, partial vs final STT, cancellation-safe playback, barge-in, timeouts and state transitions. Use local Whisper/Ollama/eSpeak adapters; fixed grounded response rendering, allowlisted tools and strict schemas. No booking based on interim STT or model inference. Handle Bangla-English, normalized names/digits, unknown info, medical advice/emergency, complaints and staff request; two retries then escalate. Integrate Asterisk LAN SIP extensions + Linphone using a version-supported ARI/media bridge (verify actual installed Asterisk capability; no public trunk). Include a dialplan fallback to test staff extension independent of AI, DTMF, hangup and dual-channel recording with disclosure, private storage and per-call timestamped transcript/summary. Log call outcomes on disconnect; release holds. Add synthetic call harness and tests for interruption, silence, drop, overlapping calls and provider failure. No promise of actual staff callback.

Acceptance gate: Two local softphones can call the test extension with no paid service; booking and mock SMS succeed; audio playback can be interrupted; both caller and agent audio/transcript linked; failure forwards to test staff; no fabricated answer or duplicate booking after cancellation. Run synthetic and SIPp tests where installed; measure latency and resource use, record missing packages/config. Local capacity is measured not assumed. If SIP unavailable, keep a documented audio harness, mark SIP gate incomplete.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 05 — React staff dashboard and administration

```text
Implement Phase 05 — React staff dashboard and administration.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/05-dashboard.md` as the detailed phase specification. SRS references: FR-3.2–3.5, FR-4.1–4.7, FR-5.1–5.4, FR-6.1–6.6, FR-7.1–7.5; §4.1; NFR-5–10.

Task: Create React + TypeScript + Vite + Tailwind dashboard using existing authenticated REST API, replacing the preview only after feature parity. Implement Overview cards/date range, open-escalation banner, requests unread count, paginated newest-first call history/search/status/date filters, call detail with protected audio player, timestamped Bangla transcript, outcome/summary/link and mark handled actor/time. Implement shared serial queue and status/manual operations, request assignment/notes/closure, reports/export if time, doctors/departments/schedules/leave/fees/packages/hospital FAQ CRUD, team role management and SMS log with fake delivery/retry. Show line health from measured local heartbeat (never static LIVE). Use English labels/Bangla data, DD/MM/YYYY, Asia/Dhaka and BDT, responsive accessible tables. Enforce authorization server-side, no cross-tenant cache leakage, prevent XSS, no secrets in frontend. Add Playwright tests and API filter tests; seed large synthetic data for performance.

Acceptance gate: Typecheck/lint/build pass; Playwright staff/admin workflows pass; tenant and role denial tested; setup changes affect next call without redeploy; mark handled decrements banner and unread counts correctly; recording authorization and XSS tests. Benchmark call list with 100k synthetic rows; report target <2 s separately from results. Mock SMS only.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 06 — Full local integration and hosted migration preparation (free gate)

```text
Implement Phase 06 — Full local integration and hosted migration preparation (free gate).

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/06-local-integration.md` as the detailed phase specification. SRS references: All Must FR; §4 interfaces; NFR-1–13.

Task: Do not activate hosted services. Integrate the free stack end-to-end on Ubuntu/Compose: PostgreSQL, local identity, workers, adapters, voice/SIP test gateway, dashboard, private storage. Add repeatable scripts for setup, smoke and cleanup, health probes, structured redacted traces, per-call component timings, metrics and alerts, retry/circuit breakers, local backup/restore and retention simulation. Test simulated SMS DLR and staff fallback. Create a provider capability matrix and migration interface contracts for future Google STT/Gemini/TTS or Azure, cloud storage, database and local licensed carrier; do not use live SDK credentials or create accounts. Keep paid work as an explicit separate decision. Resolve cross-phase defects before proceeding.

Acceptance gate: Fresh local install reproducible, all core tests and end-to-end synthetic call pass; backup restored to disposable DB; outage tests for model, DB, SIP media and worker; confirm no real patient data/no paid requests; list all remaining SRS Must and NFR failures. If free local voice quality insufficient, report evidence and alternatives; do not auto-upgrade.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 07 — Synthetic local pilot and decision gate

```text
Implement Phase 07 — Synthetic local pilot and decision gate.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/07-prototype-validation.md` as the detailed phase specification. SRS references: SRS §7 acceptance criteria; §8 open issues; NFR-1–13.

Task: Run an internal mock hospital pilot only using fabricated data and local SIP; do not recruit actual patients or expose the service. Build repeatable test scenarios for all Must acceptance criteria: confirmed booking, no capacity, concurrent serials, escalating complaint, call recording/transcript/status, search, configuration changes next call, role/tenant isolation, advice refusal, fallback. Add Bengali utterances across accents, names, mixed English, numbers, noisy 8 kHz audio; human review intelligibility/accuracy with explicit sample counts. Measure booking completion, confirmed detail accuracy, p90 response, max sustainable calls, false confirmations, safety failures and SMS simulation time. Run local load/stress at available capacity; SRS 20/500 calls and uptime are not proven by a small PC. Produce QA report with exact denominators, limitations and release-blocking defects, and a go/no-go recommendation for paid evaluation.

Acceptance gate: All local release-blocking safety, duplicate, tenant and core functional tests pass or explicit no-go. Evidence for each SRS Must, with untested/failed items marked. Provide measured vs target matrix including NFRs; human review results only if actually obtained. End with user approval gate; no hosted work yet.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 08 — Paid/hosted pilot and production — locked until user approval

```text
Implement Phase 08 — Paid/hosted pilot and production — locked until user approval.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/08-hosted-production-gate.md` as the detailed phase specification. SRS references: SRS §§2.4–2.6,4,5,7,8; all Must FR/NFR.

Task: STOP unless user explicitly authorizes paid/hosted implementation after free prototype review. Without authorization, produce only a migration checklist and no external actions. With separate approval, verify current Bangla vendor models/regions, quotas, data terms, licenses, current costs and BTRC-authorized SIP/SMS provider and sender ID. Obtain hospital/legal approval for consent/retention/data regions and HMS/source of truth; no actual patient data without approval. Implement interchangeable hosted adapters without changing business logic, approved secrets/config, staged deployment, isolated private data storage, managed DB/cache as needed, redundant SIP/fallback independent of app, TLS, RBAC/RLS, audit, backup/restore, monitoring and budgets. Use synthetic staging data first. Explicit approvals required for accounts, provisioning, charges, credentials, production traffic and real SMS. Validate carrier audio, DLR, failover, 20/500 concurrency under approved load, 1.5 s p90 and 99.9%/99.5% availability measurement windows.

Acceptance gate: Provide procurement/approval checklist and cost model; if authorized, verify staging integrations, privacy/security signoff, performance/capacity, recovery, delivery and clinical-safety gates. No claim of uptime without observation, no live deployment until separate explicit approval and pilot acceptance.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```

## Phase 09 — Optional enhancements after prototype and release gates

```text
Implement Phase 09 — Optional enhancements after prototype and release gates.

Read `AGENTS.md`, `Agent.md`, `docs/SRS.pdf`, `docs/ROADMAP.md`, `docs/PROTOTYPE_SCOPE.md`, and `docs/BUILD_LOG.md`. Inspect current code and preserve user changes. Follow the free-first scope and safety constraints. Work on this phase only. Use synthetic data, no paid APIs, no real patient/SMS/phone traffic, and no public deployment. Before privileged commands, large downloads, external services, costs, commits or pushes, request explicit authorization. Run tests, document actual results and limitations in the build log, update scope/traceability, and stop for user review before the next phase.

Read `codex/phases/09-enhancements.md` as the detailed phase specification. SRS references: SRS Should/Could: FR-1.9,2.2,2.7,2.8,2.10,3.5,4.6,5.4,6.6,7.4,7.5; §4.5.

Task: Do not extend scope until user approves a specific enhancement. First assess which Should/Could features already exist and prioritize based on verified feedback. Candidates: hospital-approved non-diagnostic symptom-to-department mapping; multi-patient bookings; verified check/reschedule/cancel; live transfer; real-time escalation and simulated notifications; reports/export; configurable agent voice and hours; audit and full Bangla UI; HMS webhooks/CSV import with idempotency, signature validation and conflict policy; morning reminders (mock only unless separately approved). Keep payments, EMR, diagnosis and outbound campaigns out of v1. Preserve current free mode and avoid expensive or external operations. Implement only selected feature with clear acceptance tests and migration strategy.

Acceptance gate: Selected feature passes regression, authorization, tenant and concurrency tests as relevant; no newly enabled paid or external service without consent. Update traceability and docs; list deferred features and approval needed for each.

Return changed files, exact run/test commands and observed results, unmet requirements, blockers, and manual verification checklist. Do not claim completion of untested tasks.
```
