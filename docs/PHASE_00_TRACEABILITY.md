# Phase 00 requirements traceability

Reviewed all 18 pages of [SRS.pdf](SRS.pdf), including the system-context and call-flow diagrams, and all of the original [ROADMAP.md](ROADMAP.md). SRS priorities apply to v1. The current authorization covers only the free, local, synthetic prototype. Hosted or carrier evidence remains a future release gate, including the roadmap's optional cloud trials and early procurement. The starter inventory and local boundaries are in [PROTOTYPE_SCOPE.md](PROTOTYPE_SCOPE.md). Observed commands and results are in [BUILD_LOG.md](BUILD_LOG.md).

**Coverage** — Partial means a starter component covers part of the requirement. Open means no qualifying starter behavior was found. The SRS has 37 Must, 9 Should and 2 Could functional requirements. Of the 37 Must items, 25 are partial and 12 are open. All 37 still require release evidence. SRS §5 gives 13 proposed NFR targets for pilot confirmation and supplies no individual MoSCoW labels.

**Free local scope (§§1–2)** — The SRS describes the eventual hosted service and its caller, front-desk and admin roles. For the current prototype, synthetic records and loopback HTTP stand in for caller and staff workflows. The roadmap's local stack guides later lab work. Cloud trials, early carrier procurement, live SMS and any patient-data collection remain deferred. Clinical advice, payments, outbound campaigns and EMR are outside v1.

## §3.1 Voice and §3.2 booking

| ID | Priority | Starter coverage and gap | Proposed acceptance evidence |
|---|---|---|---|
| FR-1.1 | Must | Partial. Per-tenant seed greeting in text. No phone answer, ring timing, uptime, or supported greeting edit. | Call two test lines, verify hospital-specific Bangla greetings and answer within two rings. Repeat across hours with monitoring for the 24/7 target. |
| FR-1.2 | Must | Open. SQLite API concurrency evidence only. | Overlap calls on the same and different lines. Check answer times, independent state and no wait behind another call. |
| FR-1.3 | Must | Partial. Optional WAV adapter and English/Bangla text keywords. Spoken recognition unmeasured. | Native-labeled regional and mixed-language audio at phone quality. Report WER/CER and exact critical-field accuracy by group. |
| FR-1.4 | Must | Partial. Optional eSpeak file output. Naturalness and barge-in uncovered. | Native listener ratings and names/digits tests. Interrupt playback and measure cutoff, stale-audio suppression and correct dialogue continuation. |
| FR-1.5 | Must | Partial. Book, doctor info, escalation and unknown branches. Package, hospital and distinct request/complaint intents are missing. | Labeled tests for every SRS intent, including overlapping, unknown and misclassified inputs. Inspect persisted intent. |
| FR-1.6 | Must | Partial. Doctor list and fees sourced by tenant. Package, FAQ and hospital answers missing. | Ask across all configured data types for both tenants, including missing facts and conflicting instructions in caller text/FAQs. Compare replies to approved data and verify explicit uncertainty. |
| FR-1.7 | Must | Partial. Narrow keyword refusal, hardcoded emergency referral. Seed emergency text is unused. | Review tenant scripts and verified destinations. Exercise varied, indirect and mixed-language requests during each booking stage and confirm no advice, writes or delay on emergency branch. |
| FR-1.8 | Must | Partial. Two failed attempts trigger escalation. No configured threshold. | Set different tenant limits, use ambiguous speech and silence, verify reprompt and escalation at configured threshold. |
| FR-1.9 | Should | Open. No live staff transfer. | LAN transfer to configured extension in hours, controlled handoff outside hours and when destination is unavailable. |
| FR-1.10 | Must | Partial. Text booked serial and brief close messages. No spoken summaries across outcomes. | Capture final audio for booking, information, refusal and escalation. Check actual outcome and committed serial where applicable. |
| FR-2.1 | Must | Partial. Text name, age, phone and doctor selection. No caller-ID default or department selection. | Book for self and a relative with caller-ID default/override, age or DOB per policy, and doctor or department choice. |
| FR-2.2 | Should | Open. No approved symptom mapping. | Ask symptom-based questions and compare suggestions to tenant mappings. Verify emergency precedence and absence of diagnosis. |
| FR-2.3 | Must | Partial. Seeded future slots and fees with capacity checks. No weekly schedule, leave, same-day rules or alternate doctor flow. Holds consume capacity after expiry/cancel. | Exercise next eligible slot, blocked/leave/full days, correct fee/time and stale offers under concurrency. Check configured alternatives when full. |
| FR-2.4 | Must | Partial. Exact match on already-entered phone/name/age at commit. UUID only, no verified phone lookup or reuse offer. | Use shared-family numbers and wrong identity attempts. Verify minimum disclosure, authorized reuse and unique tenant-scoped RH code for new patients. |
| FR-2.5 | Must | Partial. Transaction, session row lock in PostgreSQL code and unique session/serial. SQLite parallel calls got 1 and 2. | Repeat simultaneous booking and last-slot races on PostgreSQL. Verify consecutive unique serials in a fresh session, database uniqueness, bounded capacity and safe expired-hold handling. |
| FR-2.6 | Must | Partial. Text read-back and explicit affirmative token guard observed. Voice read-back, interrupted/ambiguous turns and broader retry evidence missing. | Verify all read-back fields and absence of writes before a valid answer. Exercise refusal, ambiguity, expiry, interrupted read-back, hangup and repeated confirmation. |
| FR-2.7 | Should | Open. One booking per call. | Book two distinct patients in one call with separate read-backs, confirm only one and inspect results. |
| FR-2.8 | Should | Open. Pre-commit cancellation only. | Verify phone/name policy before check, reschedule or cancel. Test wrong identity, capacity and retry handling. |
| FR-2.9 | Must | Partial. Bangla SIMULATED row created with booking. No timed delivery or delivery states beyond simulation. | Local fake gateway test from commit through timed send and delivery/failure events. Under separate carrier approval, measure receipt within 60 seconds on consented test routes. |
| FR-2.10 | Could | Open. No reminders. | Simulate Asia/Dhaka appointment morning, cancellation suppression and retry deduplication with fake SMS. |

## §3.3 Escalations and §3.4 call review

| ID | Priority | Starter coverage and gap | Proposed acceptance evidence |
|---|---|---|---|
| FR-3.1 | Must | Partial. Rules flag uncertainty, complaint/human keywords and booking failures. Spoken cases and complete complaint and unresolved taxonomy uncovered. | Test unresolved, complaint and human requests in every relevant call stage. Verify durable ESCALATED state and correct reason. |
| FR-3.2 | Must | Partial. Preview counts open escalations within its 100-call history window. No View filter or complete count. | Create an escalation outside the first page. Verify total rises by one, View filters correctly and handling lowers it by one. |
| FR-3.3 | Must | Partial. Mark handled updates a boolean. No actor, time or note. | Perform action as authenticated staff, with and without a note. Verify persisted actor/time and behavior on repeat and forbidden actions. |
| FR-3.4 | Must | Open. No Request entity or unread badge. | Trigger a non-booking request, verify linked record, tenant-scoped unread count and read-state transitions. |
| FR-3.5 | Should | Open. No real-time or delayed notifications. | Test in-app notification and fake SMS/email after configured threshold, including suppression after handling. |
| FR-3.6 | Must | Open for promised callback/window. Demo explicitly says no actual callback in its generic handoff. | Verify mock callback language is explicit. Before any real promise, test approved script, staffed and after-hours windows, ownership and absence of unwarranted promises. |
| FR-4.1 | Must | Open. Escalation count only, no selectable period/overview cards. | Seed known outcomes across periods and compare displayed totals against fixtures. |
| FR-4.2 | Must | Partial. Newest-first API history and preview status, View/handle actions. Caller/patient detail, serial, visible timestamps, duration and full tags absent. | Browser-test order, required row fields and actions for all status combinations using bilingual data. |
| FR-4.3 | Must | Open. No search or filters. | Search by phone, Bangla/English name and RH ID. Combine date/status filters and verify expected results with two tenants. |
| FR-4.4 | Must | Open. Hard limit of 100 without pagination or total counts. | Seed more than one page. Check total, range text, stable sorting and no duplicates or omissions. |
| FR-4.5 | Must | Partial. Timestamped caller/agent text in a JSON preview. No recording playback, duration or full metadata. | Inspect a call with aligned audio, chat bubbles and timestamps, required metadata and an unavailable-recording state. Test authorized access. |
| FR-4.6 | Should | Open. No extracted summary or serial link in the detail. | Compare summary to source turns and confirm serial link opens the correct tenant record. |
| FR-4.7 | Must | Open. Tenant selector only. | Change line health and verify status display plus copying the tenant's configured number. |

## §3.5 Front desk, §3.6 setup and §3.7 system

| ID | Priority | Starter coverage and gap | Proposed acceptance evidence |
|---|---|---|---|
| FR-5.1 | Must | Partial. Raw booking list with serial and Booked. Missing joined patient/phone/source, date/doctor filters and other statuses. | Compare filters and all required columns/statuses against mixed manual and AI records. |
| FR-5.2 | Must | Open. No manual add/edit/cancel/reorder on shared queue. | Race staff and AI for last slot, then edit, reorder and cancel via staff. Verify consistent queue and issued serials. |
| FR-5.3 | Must | Open. No request assignment, notes or close. | Run list, assign, note and close flows with two roles and enforce tenant boundaries. |
| FR-5.4 | Should | Open. Reports/export absent. | Reconcile aggregates across day/doctor/department with known calls, then compare CSV and Excel exports. |
| FR-6.1 | Must | Partial. Seeded doctors, departments as strings, fees and dated slots. No editing, bilingual names/degrees, weekly schedules or leave. | Admin adds/edits a doctor and applies leave/session limits. Check next-call options and validate permissions. |
| FR-6.2 | Must | Partial. Department label only. | Create/edit a department with names, description and keywords. Verify tenant-scoped persistence and optional safe mapping. |
| FR-6.3 | Must | Open. No packages. | Admin creates/edits a package with tests, price and validity. Verify next-call answers and expired-package behavior. |
| FR-6.4 | Must | Partial. Seeded greeting and unused emergency text. No hospital-info/FAQ workflow. | Create/edit approved address, directions, hours, emergency number, facilities and FAQs. Verify exact caller answers and unknown response. |
| FR-6.5 | Must | Partial. Reads live tables during demo. No supported setup edit or next-call acceptance test. | Create doctor and update fee/FAQ via admin API, then book/ask on a fresh call without restart. |
| FR-6.6 | Should | Open. No agent-settings admin workflow. | Edit greeting, voice, hours and fallback destination and verify each on next eligible call. Configurable greeting remains a Must under FR-1.1. |
| FR-7.1 | Must | Partial. SIMULATED rows have recipient/text/status. No template/time/provider report or retry. | Simulate delivered/failed statuses, inspect all log fields, retry failure and verify deduplication and no duplicate booking. |
| FR-7.2 | Must | Open. No user/team roles. | Admin invites, assigns roles and deactivates staff. Verify access and revocation, including API direct calls. |
| FR-7.3 | Must | Open. No auth or sessions. | Exercise password login, optional OTP enrollment/challenge and idle timeout. Verify failure and revocation cases. |
| FR-7.4 | Could | Open. No collapsible sidebar or signed-in user details. | Browser-test collapse and authenticated name/role display. |
| FR-7.5 | Should | Open. No business audit log. | Verify setup, escalation and manual queue events with actor, tenant, timestamp and before/after. Keep privacy access audit under NFR-8 in the Must-path work. |

## §5 Non-functional requirements

| ID | SRS target | Starter coverage and gap | Proposed acceptance evidence |
|---|---|---|---|
| NFR-1 | Response starts within 1.5 s p90 | Open. No voice latency measured. | Measure end of speech to first audible meaningful response including tool calls. Report p50/p90/p95 by scenario. |
| NFR-2 | 20 concurrent per tenant, 500 platform | Open. No concurrent voice load. | Sustained SIP and inference load at both levels, with independent state, no avoidable queue and carrier capacity evidence under approval. |
| NFR-3 | 99.9% monthly voice, 99.5% dashboard, staff fallback | Open. Health endpoint alone. | Monthly probes for both SLIs and an AI/DB-down call forwarded by independent PBX/carrier routing. |
| NFR-4 | ≥90% pilot booking completion without escalation, ≥99% confirmed doctor/date/name accuracy | Open. Text smoke only. | Define denominators with hospital. QA reviews labeled representative samples and reports both rates plus appropriate safety escalations. |
| NFR-5 | Call list/filters under 2 s at 100k calls per tenant | Open. No paginated workload or load test. | Seed 100k+ calls per tenant and time concurrent realistic search/filter/page loads. |
| NFR-6 | TLS 1.2+, AES-256 at rest, RBAC, optional OTP, password policy and OWASP controls | Open. Loopback demo without auth. | Verify transport, storage and backup settings, role and login controls, and security test evidence. |
| NFR-7 | Data-layer tenant isolation | Partial. Scoped queries/some composite FKs. No trusted tenant context or RLS. SMS FK uses only booking ID. | Exercise cross-tenant reads/writes through authenticated API, direct DB role, media, jobs and callbacks. Test FK and RLS denials. |
| NFR-8 | Purpose-limited health data, access logs, configurable retention (recordings default 12 months), AI/recording disclosure and legal compliance | Partial. Synthetic-only prompt identifies AI, transcript persists locally. No real recording, consent, access log or purge. | Review approved policy. Verify disclosure/refusal, sensitive access log, timed purge and backup retention. Get hospital/legal sign-off before real collection. |
| NFR-9 | Bangla speech/Unicode, DD/MM/YYYY, Asia/Dhaka, BDT | Partial. Bangla text and Dhaka seed dates. ISO date display, numeric times and টাকা, no verified speech. | Test Bangla names/digits, date boundary and BDT formatting in target browsers and phone audio. |
| NFR-10 | Untrained escalation handling, key actions within two clicks from call list | Partial. Preview View and Mark handled actions. No staff exercise. | Observe new front-desk users complete workflows and record clicks and success. |
| NFR-11 | Per-call traces, error alerts and sampled QA queue | Open. Stored dialogue turns only. | Trace synthetic calls end to end with redacted timings and tool events. Inject a provider failure and check alert and QA routing. |
| NFR-12 | Swappable AI providers, versioned prompts/config, automated booking tests | Partial. Provider protocols/options and automated SQLite tests. No config/prompt versioning or verified provider contracts. | Swap adapters through shared contracts, verify prompt/config history, and run booking regression and allocation tests on PostgreSQL. |
| NFR-13 | Daily backups, 30 days retained, quarterly restore, RPO 24 h / RTO 4 h | Open. Local DB/volume only. | Schedule synthetic backup drill, verify retention, restore in isolation and measure RPO/RTO. |

## §4 interfaces, §6 data model, §7 use cases and §8 open issues

| Reference | Coverage and acceptance evidence |
|---|---|
| §4.1 UI | Partial English/Bangla-data HTML preview. Test calm Bangla voice, repeated spoken numbers, full staff navigation, bilingual data, tablet and target browsers. **Could** full Bangla UI. Verify language switching and translated navigation with Bangla fixtures. |
| §§4.2–4.4 provider interfaces | LAN SIP, real-time bidirectional media, DTMF and dual-channel recordings absent. Local WAV code and classify-only Ollama are unverified. Prove local call media/control, aligned dual-channel capture, safe typed tool routing and streaming STT/TTS. Use fake delivery reports locally. Carrier licensing, forwarding and sender ID require separate approval and later evidence. |
| §4.5 REST and integrations | Starter OpenAPI observed. Token auth and staff API groups remain open. **Should** HMS webhooks for booked/cancelled/escalated. Test authorized tenant events, retries and dedupe with a fake receiver. **Should** CSV/Excel doctor/schedule onboarding. Test validation, imported rows and safe reimport. |
| §6 entity model | Hospital, Doctor, dated session, Patient, Call, TranscriptTurn, booking/Serial and SMS have starter representations. User, Department, weekly Schedule, Package, HospitalInfo/FAQ, Request and AuditLog lack full entities. Holds are an implementation addition. Test migrations, tenant-aware relations, lifecycle fields and serial uniqueness per doctor/date/session with both tenants. |
| §7.1 call flow | SQLite transcript and pre-commit confirmation are demonstrated. Figure routes refusal or repeated uncertainty to escalation. Starter explicit refusal ends `COMPLETE` with no booking. Agree expected refusal handling before a voice gate. Verify logged completion and artifacts across all outcomes. |
| §7.2 use cases | **Must** UC-1 booking has text-only evidence. UC-2 configured questions cover doctor list only. UC-3 escalation has flags and handled boolean, with no real callback. UC-4 shared front-desk queue and UC-5 hospital setup are open. **Should** UC-6 QA review is partial text history. Verify each end to end using related FR rows, including QA reporting an incorrect answer and tracing its correction. |
| §7.3 acceptance | Phone booking/SMS, distinct consecutive voice bookings, next available day, escalation count, call artifacts, searches, next-call setup, access boundaries, refusal and AI-off fallback map to FR-1.1/1.7, FR-2.3/2.5/2.6/2.9, FR-3.1–3.3, FR-4.2–4.5, FR-6.5, FR-7.2/7.3, NFR-3/7. Use cases, checklist and linked FRs require evidence even when the text analogue passes. |
| §8.1 decisions | Voice vendor/quality, line model, recording/retention and HMS are in the [decision register](PHASE_00_DECISIONS.md). Booking only remains the v1 scope. Pricing and metering stay deferred. Full Bangla UI stays Could pending staff review. |
| §8.2 demo traceability | Preserve the SRS video-to-ID mapping. The supplied SRS, including its inferred requirements, is the requirements baseline. Current data and evidence come from code and local tests. |

## Prioritized backlog

| Order | Work and gate | Primary requirements |
|---|---|---|
| 0 | Close the Phase 00 database evidence gap with a healthy local PostgreSQL integration run and verify Compose startup. The fresh SQLite HTTP replay passed. Review the decision register. | FR-2.5/2.6, NFR-7/12 foundation |
| 1 | After separate approval, run synthetic Bangla speech and LAN media feasibility with reviewed emergency/consent test scripts and measured quality/timing. Record versions and licenses. | FR-1.1–1.4/1.7, NFR-1/3/4/9 |
| 2 | Build trusted tenant identity, migrations, setup data, roles and isolation before exposure. Establish local configuration and audit boundaries. | FR-6.1–6.5, FR-7.2/7.3, NFR-6–8/12 |
| 3 | Harden booking, identity and queue rules. Exercise hold reuse, same-call/last-slot retry races, availability changes and fake SMS outbox/retry on PostgreSQL. | FR-2.1/2.3–2.6/2.9, FR-5.1/5.2, FR-7.1 |
| 4 | Add local call lifecycle, safe intent/replies, fallback, recording, configurable uncertainty, summary and structured escalations/requests. | FR-1.1–1.8/1.10, FR-3.1/3.4/3.6, FR-4.5, NFR-3/8/11 |
| 5 | Implement protected staff workflows, overview/search, setup and browser/localization evidence. Run full synthetic acceptance, outage and restore drills. | FR-3.2–3.4, FR-4.1–4.5/4.7, FR-5.1–5.3, FR-6.1–6.5, FR-7.1–7.3, NFR-5/9/10/13 |
| 6 | Keep real carrier/SMS, hospital deployment and production NFR acceptance behind explicit approval after local validation. Schedule remaining Should/Could items after the Must path is stable. | FR-2.9 delivery, §§4.2–4.3, NFR-1–13, optional rows above |

## Phase 01 evidence update

| Reference | Phase 01 evidence and remaining gate |
|---|---|
| FR-1.3, FR-1.4 | PCM16 upload uses typed, opt-in Whisper and eSpeak adapters. The real upload returned a valid WAV, with the synthetic booking phrase mistranscribed. The generated corpus includes code switching, names and noise. Regional accents, naturalness and interruption remain unverified. |
| FR-1.8 | Tests cover two uncertain or silent replies escalating and an STT timeout leaving the turn unchanged. The retry threshold is still fixed at two. |
| §§4.3–4.4 | The fake SMS boundary remains in effect. Local batch ASR/TTS and typed intent-only Ollama are isolated from booking and ran on synthetic inputs. Streaming, natural interaction and carrier delivery remain open. |
| NFR-1, NFR-4 | Measured synthetic text classification and local provider stage timings on the M4. Pilot booking rate, phone-path accuracy and audible response timing remain unmeasured. |
| NFR-9 | Bangla digits, common spoken numeric forms, Gregorian dates and DD/MM/YYYY offer/read-back display exercised. Full speech pronunciation, bilingual UI and currency formatting remain open. |
| NFR-11, NFR-12 | Benchmark provides per-stage durations and failures, package/tag metadata, and optional sampled GPU use. Local adapters and failure behavior are covered by offline tests. Runtime metrics/alerts, prompt/config history and QA workflows remain open. |

On Linux, the Phase 01 evaluator can follow an uploaded synthetic booking request through typed confirmation, including an intervening mixed reply. Tests with provider doubles verified that a valid WAV alone does not pass the booking check and that only the explicit typed affirmative creates a booking and simulated SMS. The two real decoder checks passed separately. Missing local models and speech tooling blocked enabled provider measurements. See the [Linux/NVIDIA results](voice-benchmark.md#linuxnvidia-follow-up).

Full evidence and local commands are in the [Phase 01 benchmark](voice-benchmark.md).

## Phase 00 Linux verification

The Linux SQLite replay passed over real loopback HTTP. It exercised FR-2.6's typed confirmation, the FR-2.9 simulated message record, timestamped transcript data for FR-4.5 and two tenant-scoped read checks relevant to NFR-7. These checks leave spoken confirmation, delivery, recording and trusted identity open. The parallel booking test passed on SQLite. The PostgreSQL attempt stopped before creating an isolated test schema, so FR-2.5 concurrency on the target database remains unverified. See the [Linux evidence and remaining checklist](BUILD_LOG.md#phase-00-follow-up--linux-verification).


## Phase 02 evidence update

| Reference | Phase 02 coverage and remaining evidence |
|---|---|
| FR-6.1–6.5 | Secured admin CRUD covers doctors, departments, weekly schedules, dated sessions, leave, packages, hospital fields and FAQs. Tests verified next-call doctor/fee and FAQ changes. Weekly-to-dated session generation and complete voice/staff workflows remain open. |
| FR-7.2–7.3, NFR-6 | The API verifies RS256, issuer, audience, authorized client, expiry, signed tenant/roles and active membership. Tests rejected forged credentials and front-desk access to Setup/Team. The local Keycloak realm config includes browser password login, OTP capability and idle settings. Live browser login, OTP, invitation flow, TLS and at-rest controls remain open. |
| NFR-7, §6 | Phase 02 migrations, tenant-aware relations, two synthetic tenants, RH codes, forced PostgreSQL RLS, pool reset, scoped trusted lines and private media checks ran on a disposable PostgreSQL 16.2 server. Multi-tenant API tests used local fixture signing keys. Recording capture, worker-specific access, retention and production isolation remain open. |
| NFR-9, NFR-12–13 | The secured registry adds UTC lifecycle timestamps and Dhaka display for call timestamps. Migrations and automated booking tests ran on disposable PostgreSQL. Prompt/config version history and backup/restore evidence remain open. |

See the [Phase 02 verification and remaining checks](PHASE_02_LOCAL.md).


## Phase 04 evidence update

| Reference | Phase 04 coverage and remaining evidence |
|---|---|
| FR-1.1–1.4, §4.2/4.4 | Bounded 8 kHz AudioSocket loop with endpointing, paced output, interruption and private dual-channel recording. The loopback peer passed, but the local PBX, two live SIP phones, native Bangla speech quality and live partial STT remain open. |
| FR-1.5–1.10, FR-3.1–3.6 | Reuses tenant configuration and deterministic booking/safety branches. Synthetic tests cover two silent turns, provider failure, overlap, interruption, fixed summaries, timestamps and durable escalations. Live staff handoff and policy validation remain open. The demo makes no callback promise. |
| FR-2.1–2.9 | Synthetic call booking and one simulated SMS passed using PostgreSQL RLS and an explicit keypad key after the read-back. A premature key, partial recognition and final spoken yes could not book. Disconnect marked the hold cancelled. Capacity reclamation, broader booking/identity work and the enabled spoken booking remain open. |
| NFR-1–4, NFR-8/11 | One real-provider loopback response missed the booking and took about 22 seconds to its first emitted audio frame. Synthetic timing, worker cleanup and private metadata checks are recorded. Native listening, SIP latency and load, platform uptime, retention, and hospital acceptance remain open. |

See the [Phase 04 runbook and checklist](PHASE_04_LOCAL.md).
