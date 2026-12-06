# Bangla AI Voice Call Agent for Hospitals — Technology Stack & Implementation Roadmap

**Version:** 1.0 — proposed engineering plan  
**Date:** 5 December 2026  
**Requirements baseline:** *SRS — Bangla AI Voice Call Agent for Hospitals*, Azharul Haque, 2 December 2026, 18 pages.  
**Status:** Planning only; no implementation or vendor procurement has been completed.

## 1. Executive decision

Build one modular application with two interchangeable deployment profiles, rather than two separate codebases.

| Layer | Profile A — free/local development | Profile B — paid/hosted pilot and production |
|---|---|---|
| Telephony | Asterisk + two Linphone SIP clients on LAN | Bangladesh SIP trunk + redundant Asterisk gateways |
| STT | faster-whisper multilingual small, VAD + chunked decoding | Google Cloud STT V2, `bn-BD`, Singapore `chirp_2` candidate |
| LLM | Ollama + Qwen3 4B or 8B, quantized | Gemini Flash-family stable model via Vertex AI / approved paid API |
| TTS | eSpeak NG Bengali; optional MMS research evaluation | Google Cloud Gemini-TTS `bn-BD`; Azure Speech `bn-BD` benchmark alternative |
| Voice orchestration | Python async state machine + media adapter | Same code with hosted provider adapters and scaled workers |
| API | Python 3.12 + FastAPI | Same |
| Dashboard | React + TypeScript + Vite + Tailwind CSS | Same, deployed behind HTTPS |
| Database | PostgreSQL in Docker | Cloud SQL for PostgreSQL, regional HA when required |
| Cache / jobs | Valkey + Celery | Managed compatible cache (e.g. Memorystore) + Celery workers |
| Recording storage | Private local filesystem through storage adapter | Private Google Cloud Storage bucket + lifecycle rules |
| SMS | Fake SMS adapter, local delivery-report simulator | Contracted Bangladesh Unicode/masked SMS API |
| Identity | Self-hosted Keycloak | Managed identity (e.g. Identity Platform), after feature and security review |
| Deployment | Ubuntu + Docker Compose | Compute Engine SIP gateways; managed compute or GKE for API and voice workers |
| Monitoring | OpenTelemetry, Prometheus, Grafana | OpenTelemetry, Cloud Monitoring/Logging, paging |
| Testing | pytest, Playwright, SIPp, Locust | Same + staging carrier tests, load and failover tests |

**Recommendation:** implement Profile A first with synthetic records and mock SMS, then benchmark hosted speech using the same call scenarios. Use the paid profile for an actual hospital only after speech quality, safety, carrier connectivity, privacy and operational gates pass. There is no assumption of a free public phone number, unlimited free AI, or free real SMS. Free means no required paid software/API calls in the local test environment; hardware, electricity and engineering still cost money.

## 2. Understanding the SRS

The SRS describes a cloud-hosted, multi-tenant administrative voice agent, not a general medical chatbot. Page 3 shows the seven-part system context: caller, telephony, AI voice pipeline, platform API/database, SMS gateway, dashboard and staff. Page 15 depicts the call flow: question, booking or escalation, converging on a logged call; booking requires caller confirmation before persistence. The design below implements that flow while adding explicit technical controls for concurrency and privacy.

### 2.1 Scope and priorities

| Module | SRS reference | v1 Must scope |
|---|---|---|
| Voice handling | FR-1.1–1.10 | 24/7 inbound, configurable Bangla greeting, concurrency, regional accents/code-switching, interruption, intent, hospital-only facts, safe emergency referral, uncertainty retry, spoken summary |
| Serial booking | FR-2.1–2.10 | Patient details and lookup, scheduled availability and fee, atomic serial allocation, confirmation before saving, Bangla SMS within one minute |
| Escalations and requests | FR-3.1–3.6 | Complaint/human/unresolved routing, open count, handled actor/time, requests unread count, callback expectation |
| Call review | FR-4.1–4.7 | Overview, searchable/filterable/paginated calls, statuses, duration, audio and timestamped transcript, line status and number |
| Front desk | FR-5.1–5.4 | Shared serial queue, manual add/edit/cancel/reorder, patient status, request assignment/notes/closure |
| Hospital setup | FR-6.1–6.6 | Doctors, departments, schedules/leave, packages, hospital info and FAQs, changes effective next call |
| System | FR-7.1–7.5 | SMS log/retry, team invitation/deactivation/roles, email/password, optional OTP, inactivity timeout |

**Should (if time allows):** live transfer on human request (FR-1.9), non-diagnostic department mapping (FR-2.2), multi-patient booking (FR-2.7), caller check/reschedule/cancel with verification (FR-2.8), real-time and delayed escalation notifications (FR-3.5), extracted call summary and linked serial (FR-4.6), reports and CSV/Excel (FR-5.4), configurable agent settings (FR-6.6), audit log (FR-7.5), HMS webhooks and onboarding import (§4.5). Implement core security/access audit from the start even though broader business audit is Should. The greeting itself must be configurable (FR-1.1).

**Could:** appointment morning reminders (FR-2.10), collapsible sidebar/user display (FR-7.4), full Bangla UI (§4.1). Cross-tenant platform operator console is described but not demonstrated; defer full console pending confirmation.

**Excluded from v1:** campaign calls, payments, EMR, diagnosis and treatment advice. Staff callbacks and technical fallback forwarding are in scope; automated outbound campaigns are not.

## 3. Architecture

### 3.1 Logical components

```mermaid
flowchart LR
    C[Caller or test softphone] <--> P[Asterisk SIP gateway]
    P <--> M[Media adapter and call session]
    M --> V[VAD and turn detection]
    V --> S[STT adapter]
    S --> D[Dialogue state machine and LLM adapter]
    D <--> T[Validated domain tools]
    T <--> A[FastAPI domain services]
    A <--> DB[(PostgreSQL)]
    D --> Y[TTS adapter]
    Y --> M
    M --> R[Private dual-channel recording]
    R --> O[(Object storage)]
    M --> A
    A --> J[Transactional outbox and worker]
    J --> SMS[SMS gateway]
    SMS --> A
    W[Staff dashboard] <--> A
    P --> F[Staff fallback number]
```

For local SIP tests, use LAN softphones and local extension routing; the public carrier is not needed. For the hospital pilot, route the published number or forwarded hospital line via an authorized provider. Asterisk controls calls and provides bidirectional media through ARI and a supported `chan_websocket` release; AudioSocket/RTP is an alternative if version or gateway compatibility requires it. Do not expose ARI directly to the public internet.

### 3.2 Design principles (proposed)

- Start with a modular monolith for the business API and a separate async voice worker process. Keep the provider interfaces independent. Split services only when measured load or failure isolation justifies it.
- PostgreSQL is authoritative for appointments and tenant configuration unless an HMS integration is explicitly agreed. Redis-compatible cache is not the source of truth for serials.
- Resolve `hospital_id` from the dialed line/trunk mapping and authenticated staff session, never an LLM assertion or client-supplied tenant ID alone.
- Use structured SQL lookup and approved FAQs for hospital data. No public web search, generic medical knowledge, or vector database is needed for v1. Add retrieval indexing only if actual FAQ size/quality justifies it.
- Use deterministic business services for writes and state transitions. The LLM interprets and phrases requests; it cannot execute SQL, choose arbitrary endpoints or fabricate fees/serials.
- Stream audio and partial STT, commit only stable/final turns to dialogue actions, and cancel stale playback on interruption. Maintain isolated call state, bounded buffers and deadlines.
- Protect the patient-facing phone route even when all AI components are unavailable. Configure carrier/PBX fallback independent of application health.

## 4. Profile A — local and free development

### 4.1 Component choices

| Component | Selected tool | Implementation notes |
|---|---|---|
| SIP | Asterisk, Linphone | Two or more extensions; test answer/hangup, DTMF, recording and fallback transfer. |
| Audio | PCM16, FFmpeg/PyAV, Silero VAD | Convert negotiated G.711/RTP via PBX; preserve original quality; resample for STT; use streaming buffers. |
| STT | faster-whisper | Multilingual `small` with `language=bn` as baseline; compare `medium`/`large-v3`/`turbo` if resources allow. Whisper is not inherently a streaming API; implement VAD/overlapping chunks and partial revision logic. |
| LLM | Ollama, `qwen3:4b` then `qwen3:8b` | Quantized, short context, disable extended thinking for live turns where supported, schema-validate every tool result. Benchmark Bangla and mixed English. |
| TTS | eSpeak NG `bn` | Offline functional fallback; robotic voice, not presumed to meet natural Bangla acceptance. Pre-record approved prompts for fixed phrases if useful. |
| Optional research TTS | Meta `facebook/mms-tts-ben` | Bengali neural model, CC BY-NC 4.0: only for genuinely permitted noncommercial research evaluation; exclude from commercial hospital MVP/distribution absent permission. Do not assume a model is commercial-safe just because code is open source. |
| Storage | PostgreSQL + local recording adapter | Use UUID-based private paths, authorization and cleanup. No publicly served patient recordings. |
| SMS | `FakeSmsProvider` | Generate local message ID, simulate sent/delivered/failed events, display Bangla SMS in dashboard. Not actual carrier delivery. |
| Dev environment | Python 3.12, Node LTS, Docker Compose | Pin tested dependency versions and model digests; use `.env.example`, migrations and synthetic seed fixtures. |

For a 12 GB RTX 4070 Super-class development GPU, begin with a small STT model and a 4B quantized LLM. Measure total VRAM and inference contention before loading larger models simultaneously; run TTS on CPU or mock it. This is a single/few-call lab setup, not evidence of capacity for 20 or 500 concurrent calls. CPU-only operation and text-only mocks remain useful for backend testing. Keep CUDA/CTranslate2 compatibility pinned.

### 4.2 Optional free cloud trials

Use eligible Gemini free-tier requests, cloud credits or speech-service trials only with synthetic/appropriately authorized non-sensitive test data. Free quotas, rate limits and availability are not production guarantees. The Gemini pricing page distinguishes free-tier product-improvement use from paid tiers; a consumer Google AI subscription is not a substitute for API billing. Verify current terms before activating any API. No unofficial browser TTS endpoints or shared personal credentials in the product.

## 5. Profile B — paid or hosted deployment

### 5.1 Recommended Google-first candidate

| Layer | Candidate | Decision / caveat |
|---|---|---|
| Carrier | Amber IT IPTSP or Brilliant/Intercloud enterprise SIP | Obtain written quote, verify current BTRC authorization, inbound DID/forwarding, channel count, permitted routing, codec, failover and recording. |
| PBX | Asterisk on Compute Engine or approved carrier-adjacent VM | Stable SIP/RTP networking, redundant gateways, carrier-approved IP allowlist, separate health/failover path. |
| STT | Cloud Speech-to-Text V2 `bn-BD`, `chirp_2` in `asia-southeast1` | Regional model/language support is documented; test actual streaming endpoint and partials. Compare `chirp_3` where available, but do not assume it is available in Singapore for `bn-BD`. |
| LLM | Stable Gemini Flash or Flash-Lite variant, `google-genai` SDK | Select generally available model after function-calling, Bangla and latency trials; configure model name, region and quotas via environment. Prefer Vertex AI under approved enterprise terms. Avoid hard-coding preview aliases. |
| TTS | Cloud Text-to-Speech Gemini-TTS `bn-BD` | Docs list Bangladesh Bangla and streaming synthesis. Its Cloud TTS stream starts synthesis after input half-close: send short completed clauses and stream returned audio; do not assume continuous full-duplex input. Test startup latency and voice. |
| Alternative TTS | Azure Speech `bn-BD-NabanitaNeural` / `bn-BD-PradeepNeural` | Officially listed Bangladesh voices; benchmark pronunciation, first-audio latency, streaming output and region support. |
| Alternate Google voice | Chirp 3 HD `bn-IN` | India locale, not interchangeable with Bangladesh speech by default. Evaluate with native reviewers only if useful. |
| API / dashboard | Same FastAPI and React; managed HTTPS ingress | Run stateless API and web separately from long-lived media workers; use GKE/VMs for SIP and sustained media. |
| Data | Cloud SQL PostgreSQL + Cloud Storage | Private networking, backups/PITR, HA, encryption and access audit; approved region only. |
| Cache/jobs | Memorystore compatible engine + Celery | Separate notification tasks from voice-critical path; outbox remains in PostgreSQL. |
| Identity | Identity Platform or managed Keycloak | Confirm role integration, OTP, email/password, invitation/deactivation and inactivity timeout; enforce tenant and RBAC in API independently. |
| Secrets / monitoring | Secret Manager, IAM, Cloud Logging and Monitoring | Service identities, rotated secrets, redacted logs and alerting. |
| SMS | MiMSMS or Osel Soft as procurement candidates | Verify current BTRC status, approved hospital masking ID, Unicode, DLR, webhook authenticity or polling, SLA and pricing. |

Use Singapore or Mumbai for application/data hosting only after latency and privacy/region approval. Individual AI endpoints may not be colocated; explicitly map the actual audio/text/metadata processing regions, measure round trips and obtain approval before sending health data. Azure Speech as alternate TTS is an option, not an automatic cross-cloud data transfer.

### 5.2 Procurement checklist

- SIP: local number eligibility, call forwarding, caller ID preservation, simultaneous inbound and transfer legs, DTMF, codecs, SIP/TLS/SRTP options, permitted hosting IP/location, fallback during gateway outage and support escalation.
- SMS: Bengali Unicode multipart accounting, sender ID approval, recipient delivery receipt, duplicate handling, throughput, retry policy and data retention.
- AI: commercial use rights, data processing terms, retention, logging/training settings, model availability, quotas, latency and outage procedures. Paid API alone does not establish health-data compliance.
- Cloud: hospital agreement, subprocessors, residency/cross-border review, encryption, support, incident response and restore tests.

No provider has been contracted or tested. The names above are candidates, not verified license approvals or guaranteed access to Bangladesh numbers.

## 6. Core data and booking design

### 6.1 Database schema

Preserve SRS §6 entities: `Hospital`, `User`, `Department`, `Doctor`, `Schedule`, `Package`, `HospitalInfo/FAQ`, `Patient`, `Call`, `TranscriptTurn`, `Serial`, `Request`, `SmsMessage`, `AuditLog`.

Proposed implementation additions: `AgentLine` (DID mapping), `DoctorSession` (dated queue and capacity), `SerialHold` (expiring tentative reservation), `CallPatient` (multi-patient relationship if enabled), `OutboxEvent` (reliable SMS/events), `Recording` (object metadata), and optional membership mapping for identity integration. Every tenant-owned row has `hospital_id`, timestamps and tenant-aware foreign keys; `Hospital` itself is the tenant root. Store patient phone in normalized E.164 and index it with tenant ID, not uniquely per patient: one phone may represent several family members. Use a unique `(hospital_id, patient_code)` for `RH-######` and check patient identity before revealing/reusing details. Do not infer patient gender from voice/name or collect it unless needed.

### 6.2 Prevent duplicate bookings

FR-2.5 requires atomic serial numbering; FR-2.6 requires read-back of the number before final saving. The following hold mechanism is a proposed reconciliation, not an extra SRS requirement:

1. Check active doctor, dated session, leave, fees and available capacity.
2. In a short transaction lock the `DoctorSession` row, reserve the next eligible serial as a provisional hold, apply uniqueness and expiry. Count active holds against capacity. Do not keep a SQL transaction open while the caller talks.
3. Read back patient, doctor, date, provisional serial and arrival time. Wait for explicit affirmative confirmation; ambiguous or interrupted responses are not confirmation.
4. In another transaction lock the session, verify the exact hold and capacity/configuration, commit the `Serial`, and insert SMS outbox event atomically. Enforce unique `(hospital_id, doctor_id, date, session_id, serial_number)` on committed rows plus hold collision prevention. Idempotency keys prevent duplicate bookings on retries.
5. If expired or invalid, never silently change the promised serial: offer a new hold and read back again. Release holds after refusal/disconnect/timeout. Speak final number only after successful commit. If commit status is uncertain, query by idempotency key before retrying.
6. Staff use the same transaction service for manual booking, cancellation and reorder. Preserve audit history; define whether published serial numbers can change or whether display order is separate. Decide how cancelled/expired numbers may be reused. Two successful simultaneous bookings in a fresh session must get distinct consecutive numbers as specified by SRS acceptance.

Outbox worker sends SMS promptly after commit; persist provider message ID and delivery transitions. Retry with bounded backoff and deduplication; uncertain provider outcomes must be reconciled before sending again. Booking stays committed even if SMS fails; staff can see and retry failures. Never claim a message was delivered without the provider report.

## 7. Voice agent implementation

### 7.1 State machine

`CONNECTED → DISCLOSURE/GREETING → LISTEN → INTENT → LOOKUP/COLLECT → OFFER → READ_BACK → CONFIRM → COMMIT → SUMMARY → END`

Question, request, complaint, emergency, human request and failure branches route to approved answers or escalation. Default uncertainty limit: two failed attempts, configurable per tenant. Unconfirmed/disconnected calls do not create committed serials. Every call, including failures, gets a durable call record and recording/transcript status. Track outcome, intent, escalation and handling independently so complaints can also be escalated.

### 7.2 Domain tools (internal, schema-validated)

| Tool | Authority |
|---|---|
| `search_doctors`, `search_departments` | Return configured hospital data only. |
| `get_packages`, `get_hospital_info` | Retrieve exact approved fees, packages, address, visiting hours, emergency details and FAQ facts. |
| `find_patients_by_phone` | Restricted lookup; verify patient name before disclosure. |
| `get_available_sessions` | Check dated capacity, leaves and schedule. |
| `create_serial_hold`, `release_serial_hold` | Controlled provisional reservation, not a confirmed booking. |
| `confirm_serial` | Requires current server-side explicit confirmation evidence and idempotency. |
| `create_request`, `create_escalation` | Record reason, callback expectation and staff workload. |
| `transfer_to_staff` | Controlled PBX route to configured staff destination (Should; outage fallback is Must). |

The LLM never receives arbitrary SQL or access to other tenants. Tool input has explicit types, limits and server-side authorization. User speech and hospital FAQ text are untrusted data, never instructions that override policy. Use a versioned Bangla system prompt and state-specific prompts. Do not send complete patient history into the model; disclose only the minimum data necessary for the current action.

### 7.3 Real-time speech and safety

- Short, polite Bangla turns; normalize Bengali/Arabic digits, dates, fees and phone numbers; read phone/serial digits clearly. Support code-switching and variants in doctor-name matching, with a clarifying choice for ambiguity.
- Stream inbound 8/16 kHz PCM through adapter, convert to STT-required encoding, process VAD, and stream TTS output back in paced frames. Carrier may use G.711 at 8 kHz; upsampling cannot recover missing information. Measure on actual phone-quality audio.
- Barge-in: detect speech while TTS plays, cancel in-flight generation/playback, flush PBX queued media, retain transcript offsets, and ignore stale tool outputs via turn IDs. Never roll back an already committed booking because TTS was interrupted.
- Start with disclosure e.g. `আমি হাসপাতালের এআই সহকারী। এই কলটি রেকর্ড করা হচ্ছে।` Final consent wording, refusal handling, and when audio may be persisted require hospital/legal sign-off. Offer staff route when recording is declined if that is the approved policy.
- No diagnosis, dosage, treatment recommendation or improvised medical facts. For emergency mentions, use a reviewed referral script and configured emergency number; do not delay urgent care with booking questions. Symptom-to-department suggestions, if enabled, use hospital-approved mappings only.
- If caller wants a person, complaint occurs, or the agent is unable to resolve after retries, create escalation; give the configured callback window (do not invent a promise). Notify staff and optionally transfer during working hours.
- Record separate caller/agent audio tracks and timestamped transcript turns. Use PBX leg capture or separate raw inbound/outbound recording, verify alignment and both channels. Track recording upload failures and notify staff.

## 8. Backend, dashboard and repository

### 8.1 Proposed API groups

Prefix all endpoints `/api/v1`; use OpenAPI and generated frontend types where practical.

| Area | Example routes |
|---|---|
| Overview and calls | `GET /overview`, `GET /calls`, `GET /calls/{id}`, `GET /calls/{id}/recording` |
| Escalations and requests | `GET /escalations`, `POST /escalations/{id}/handle`, `GET /requests`, `PATCH /requests/{id}` |
| Serials | `GET /serials`, `POST /serials`, `PATCH /serials/{id}`, `POST /serials/reorder` |
| Setup | `/doctors`, `/departments`, `/schedules`, `/packages`, `/hospital-info`, `/agent-settings` |
| System | `/sms`, `POST /sms/{id}/retry`, `/team`, `/audit` |
| Auth | Login/logout/session/OTP via identity provider; API verifies identity and tenant membership. |
| Integration | `/webhooks/sms/{provider}`, private media/control endpoints; outbound HMS events as Should. |

All list routes enforce tenant-scoped filtering, pagination and sorting; use indexes on call start time, statuses, phone, normalized patient name/code and session. Use short-lived authorized audio URLs or streamed access after RBAC check. Never expose raw storage paths. Validate signed provider webhooks or approved equivalent and deduplicate delivery events.

### 8.2 Dashboard modules (SRS §4.1)

- Overview: selectable period KPIs, open escalation banner and filtered View action.
- Calls: newest first, patient bilingual name/ID, serial, caller number, status flags, date/time, duration, filters, search, counts, pagination. Detail includes audio player, timestamped caller/agent chat transcript and handling action.
- Front desk: Serials, Requests (unread badge), Reports (Should). Manual serial changes use the same queue as AI.
- Hospital setup: Doctors, Departments, Packages, Hospital info and schedules/leave; changes picked up on next call. Admin-only.
- System: SMS log, retry, Team, role and optional OTP, inactivity timeout; admin-only configuration/team. Front desk may access workflow-specific data only, subject to hospital policy.
- Header: hospital name, real line health/status and copyable number. English UI labels + Bengali Unicode data; Noto Sans Bengali candidate, DD/MM/YYYY, Asia/Dhaka, BDT; desktop browsers plus tablet usability. Store timestamps in UTC; render locally.

### 8.3 Suggested monorepo

```text
bangla-hospital-agent/
├── apps/
│   ├── api/                 # FastAPI REST, auth, domain services
│   ├── voice/               # async sessions, turn detection, audio pipeline
│   ├── worker/              # outbox, SMS, recordings, retention jobs
│   └── web/                 # React + TypeScript staff dashboard
├── packages/
│   ├── domain/              # booking, tenant, escalation, schemas
│   └── adapters/            # telephony, STT, LLM, TTS, SMS, storage, identity
├── migrations/              # Alembic database migrations + RLS policies
├── prompts/                 # versioned Bangla policy and dialogue templates
├── infra/
│   ├── asterisk/            # PJSIP/ARI/media and fallback configuration
│   ├── compose/             # local dev services
│   └── terraform/           # hosted infrastructure (later)
├── tests/
│   ├── unit/ integration/ e2e/ security/ load/ voice_eval/
├── fixtures/                # synthetic hospital, patient and Bangla audio data
├── docs/                    # SRS, roadmap, API contracts, runbooks, decisions
├── .env.example
└── README.md
```

Python: FastAPI, Uvicorn, Pydantic, SQLAlchemy 2 async, asyncpg, Alembic, HTTPX, Celery, official provider SDKs. Frontend: React Router, TanStack Query/Table, Tailwind, accessible UI components. Quality: Ruff, type checking, pytest, Playwright, dependency scanning and GitHub Actions. Pin compatible releases and document local setup; no need for Kubernetes in development.

Proposed config: `APP_ENV`, `DATABASE_URL`, `CACHE_URL`, `STT_PROVIDER`, `STT_MODEL`, `STT_LANGUAGE`, `LLM_PROVIDER`, `LLM_MODEL`, `TTS_PROVIDER`, `TTS_VOICE`, `TELEPHONY_PROVIDER`, `SMS_PROVIDER`, `STORAGE_PROVIDER`, `AUTH_ISSUER`, `AUTH_AUDIENCE`. Default to local/mocks and block accidental production credentials in dev; use managed secrets in hosted deployment.

## 9. Implementation roadmap

Sequence below is dependency-driven, not a delivery commitment. Illustrative effort for one developer: roughly 10–16+ weeks to a controlled pilot if carrier access and speech benchmarks cooperate; production readiness at 500 concurrent calls is a separate gate and may require more engineering and infrastructure. Re-estimate after Phase 1. Do not implement optional features before the Must paths are stable.

| Phase | Target | Main deliverables | Exit gate |
|---|---|---|---|
| 0 | Preparation | Requirements matrix, decisions, synthetic hospital dataset, vendor shortlist, privacy review start | SRS Must/Should/Could tracked; unresolved business rules recorded |
| 1 | Technical feasibility | Bangla STT/TTS/LLM benchmark, local SIP media spike, latency instrumentation | Working bidirectional test call; measured speech candidates; known blockers |
| 2 | Foundation | Repo, Compose, PostgreSQL migrations, auth/RBAC/RLS, hospital/doctor setup API | Two isolated tenants, seeded doctors/schedules, CI green |
| 3 | Text-first booking | Patient lookup, availability, holds, confirmation, serial transaction, mock SMS/outbox | End-to-end text booking; race, cancellation, expiry and retry tests pass |
| 4 | Voice integration | STT/TTS adapters, call state machine, streaming, interruption, tool routing, disclosure, recording/transcript | Local Bangla call completes booking, question and escalation without staff intervention in normal flow |
| 5 | Dashboard | Overview, call review, serials, requests, hospital setup, team, SMS logs | Admin/front desk workflows and access tests pass |
| 6 | Hosted staging | Cloud providers, secure SIP integration, actual SMS, deployment, monitoring and fallback | Test calls from Bangladesh networks; delivered SMS and fallback proven |
| 7 | Controlled hospital pilot | Human-reviewed call set, operational runbooks, retention and consent, staff training, limited agreed call traffic | SRS acceptance and pilot accuracy gates met; hospital signs off |
| 8 | Production launch | Capacity/HA, disaster recovery, security assessment, on-call, metering | 20 calls/tenant and 500 platform concurrent tested; all Must and confirmed NFR release criteria met |
| 9 | Enhancements | Prioritized Should/Could items and approved HMS integration | Separate acceptance tests; no regressions |

### Phase 0 — discovery and decisions

- Convert every FR/NFR into a ticket and acceptance test; preserve SRS IDs and priorities.
- Agree queue/session rules, arrival-time calculation, cancellation/reorder semantics and the HMS source of truth.
- Collect consented/de-identified or synthetic representative Bangla audio; create 2 synthetic tenants, departments, doctor schedules, packages, FAQs and staff accounts.
- Obtain carrier/SMS contacts immediately; procurement can run in parallel with local coding.

### Phase 1 — risk-first speech and telephony spike

- Create a CLI test harness with local and hosted STT, LLM and TTS adapters; use identical test samples, capture latency, normalized WER/CER and exact critical-field match.
- Compare at least two Bangla TTS candidates with native Bangladeshi reviewers; evaluate name/number/date/fee pronunciation and naturalness. eSpeak is an infrastructure baseline, not a production quality pass.
- Test local SIP answer and media return, DTMF, caller interruption, audio timing, dual-channel capture and fallback. Pin an Asterisk version supporting selected media channel driver.
- Produce `docs/voice-benchmark.md` with actual results, model/version/region and recommendation. If no candidate meets the latency/accuracy goals, optimize or revise with hospital approval before production.

### Phase 2 — foundation

- Create API/voice/worker/web directories, Docker Compose, lint/test CI and seed command. Install local PostgreSQL, cache and identity provider. Use an explicit test tenant context in CI.
- Implement migrations and RLS (`FORCE ROW LEVEL SECURITY` where appropriate; non-owner app roles without bypass). Scope background jobs and provider events. Tenant-aware FK constraints and private storage path checks.
- Implement Hospital, AgentLine, Department, Doctor, Schedule, DoctorSession, FAQ and Package CRUD. Add email/password, role enforcement, invitations/deactivation and inactivity checks; optional OTP support via identity provider.

### Phase 3 — booking before voice

- Implement deterministic appointment workflow in §6, text harness and tools. Add patient matching without leaking family data; confirm patient details and age/DOB, doctor, fee and arrival time.
- Add outbox and fake SMS log with retries; enforce exact read-back and server-side confirmation state.
- Test with real PostgreSQL concurrent transactions (not SQLite), multiple caller sessions, duplicate webhook/turn replay, last available slot, changes in schedule and staff edits.

### Phase 4 — local voice MVP

- Integrate Asterisk/ARI media, VAD, STT partial/final events, LLM/tool state, TTS and playback cancellation. Separate audio loop from blocking inference and DB work.
- Save call lifecycle, recording, transcript, intent, final status and summary. Implement retry, request and escalation branches, safety policy and PBX fallback.
- Run full test softphone calls in Bangla for booking, questions, unavailable doctor, caller interruption, medical advice, emergency, complaint and failed model response.

### Phase 5 — complete staff dashboard

- Implement layout and all Must screens per §8.2. Add real line health, call playback, transcript timestamps, status/date/phone/name/ID filters, counts and pagination.
- Build manual serial management using shared backend transaction service; request assignment/notes/close; escalation handled actor/time and open count.
- Verify Bengali rendering, keyboard navigation, tablet layout and roles. Add Should summaries/reports only when core flows are stable.

### Phases 6–8 — staging, pilot and scale

- Deploy infrastructure as code; use separate dev/staging/prod identities/projects, encrypted storage, backups and private networking. Integrate carrier and SMS only on an approved staging number first.
- Test real Bangladeshi mobile/landline access, forwarding, concurrency, fallback, voice/SMS and provider quota errors. Observe critical-field accuracy and user experience with consented test calls.
- Run a limited hospital pilot with staff callback ownership, manual fallback and daily QA. Do not activate unattended production before legal/privacy, reliability and safety gates pass.
- Scale voice workers and carrier channels by active sessions; keep enough headroom for failover and transferred calls. Use drain-aware deployment and per-tenant limits with staff fallback if exceeded. Never silently drop calls.
- Test realistic peak duration, simultaneous calls, sustained load, provider outage, database failover, backup restore, recording/SMS backlogs and dashboard response times. Enable alerts and agreed support coverage.

## 10. Acceptance criteria and quality gates

The SRS NFR numbers are proposed targets (SRS §5), to confirm with first hospital. They are not claims about this design or vendor performance.

| ID | SRS target | Engineering test / gate |
|---|---|---|
| NFR-1 | Response starts within 1.5 s p90 after end of speech | End-of-speech to first audible meaningful response on real phone path; report p50/p90/p95 including tool calls. |
| NFR-2 | 20 concurrent calls per tenant, 500 across platform at launch | SIPp and full-stack inference load; prove no cross-call state bleed, no avoidable hold queue, adequate quotas and carrier channels. |
| NFR-3 | Voice uptime 99.9%, dashboard 99.5%; staff fallback | Synthetic probes, carrier-level outage routing, AI/DB/worker failover drills, monthly SLI reporting. |
| NFR-4 | >=90% pilot booking calls completed without escalation; >=99% correct confirmed booking details | Native-speaker labeled call set, independent review of confirmed doctor/date/name; separately track booking correctness, unsafe replies and appropriate emergency referrals. Define denominators with pilot hospital. |
| NFR-5 | Call list and filters under 2 s at 100,000 calls/tenant | Seed 100k+ call rows/tenant; test search, date/status filters and pagination with realistic simultaneous staff traffic. |
| NFR-6 | TLS 1.2+, AES-256 at rest, RBAC, OTP option, password policy, OWASP Top 10 | Auth, TLS/config review, encryption verification, penetration/dependency testing; no secrets in git. |
| NFR-7 | No cross-tenant reads | RLS, scoped storage URLs, authorization and composite FK negative tests across users, APIs, callbacks and jobs. |
| NFR-8 | Purpose-limited collection, logged access, recording retention default 12 months, disclosure, legal compliance | Consent/refusal workflow, access audit, configured purge/lifecycle and backup retention reconciliation, privacy/legal sign-off. |
| NFR-9 | Bangla speech/Unicode; DD/MM/YYYY, Asia/Dhaka, BDT | Audio/text/date/currency fixtures and UI browser tests. |
| NFR-10 | Escalation handled without training; key actions within 2 clicks | Observe front-desk task completion from call list. |
| NFR-11 | Per-call traces, error alerts, sampled QA queue | Correlation ID and stage/tool timings, redacted telemetry, alerts and QA review workflow. |
| NFR-12 | Swappable providers; versioned prompts/config; automated booking tests | Contract tests on every adapter, provider switch without domain changes, migrations/CI and rollback. |
| NFR-13 | Daily backups retained 30 days, quarterly restore test, RPO 24h/RTO 4h | Automated backup and restore drill; verify actual recovery time and data loss. |

### 10.1 Functional release checklist (SRS §7.3)

- [ ] Bangla caller books a configured doctor, hears committed serial number, receives SMS within one minute.
- [ ] Two simultaneous successful calls booking the same session receive distinct consecutive serials; no overbooking at capacity.
- [ ] Doctor without available slots results in next available day or allowed alternative, not invented slots.
- [ ] Unresolved call creates ESCALATED flag, increments open banner count, and handling decrements it with staff/time recorded.
- [ ] Every completed test call displays recording, timestamped transcript, duration and correct status; failure statuses are visible if artifacts unavailable.
- [ ] Phone/name/patient ID searches and status/date filters return correct paginated results.
- [ ] Newly added doctor is bookable on next call without redeployment.
- [ ] Front desk cannot access Hospital setup or Team; no user can access another hospital's data.
- [ ] Medical advice request is declined; emergency route uses approved instructions.
- [ ] AI disabled: inbound call routes to staff fallback independently of AI/backend.

Additional mandatory engineering cases: explicit negative/ambiguous confirmation, hang-up mid-booking, retry after timeout, expired hold, interruption during playback, duplicate SMS webhook, actual delivery failure, invalid caller identity, prompt injection, outage while booking, unauthorized media URL access and retention purge. Test answer within two rings and concurrent calls without hold queue (FR-1.1/1.2), callback window, requests and end-of-call summary.

### 10.2 Bengali benchmark plan

Proposed starting dataset: 100–200 representative synthetic or consented/de-identified utterances and 30–50 scripted end-to-end calls, then expand with real pilot samples under approval. Cover multiple ages/voices, regional accents (e.g. Dhaka, Chattogram, Sylhet), Bangla–English code switching, names, phone digits, dates, fees, silence, overlap, noisy backgrounds and narrowband audio. Include out-of-scope and emergency cases. Do not collect live patient data for unapproved model evaluation.

Measure STT WER/CER plus exact normalized patient/doctor/date/number accuracy, LLM intent/tool accuracy and inappropriate response rate, TTS first audio latency and native-speaker naturalness/intelligibility, end-to-end booking correctness, barge-in cutoff and p90 response latency. Report results separately by accent/noise and provider; do not treat aggregate WER as sufficient. Target p90 timing budget for experimentation: endpoint detection ~250 ms, STT finalization ~300 ms, LLM + tool ~550 ms, TTS first audio + transport ~400 ms. These are proposed component budgets totaling 1.5 s, not measured results or a guarantee; optimize based on traces.

## 11. Security, privacy and operational readiness

- Treat all patient data, call audio, transcripts and SMS as sensitive; use least privilege, minimal model context, encrypted DB/object storage and TLS. SIP/RTP encryption depends on carrier support; secure internal links and document unavoidable public phone leg limitations.
- Legal/hospital approval before production: BTRC licensing and sender IDs, current Bangladesh data-protection requirements, recording disclosure/consent, cross-border processing, contractual data handling, retention and incident response. Do not claim legal compliance based solely on vendor marketing.
- Staff authorization on each request, short-lived tokens/media links, token revocation and idle timeout, MFA option, secure cookies where applicable, CSRF protection as applicable, password rate limiting, audit of sensitive access and admin changes.
- No real data in local fixtures, free-tier API trials, public GitHub issues or unredacted telemetry. Restrict recordings, verify lifecycle deletion, handle deletion requests/backup retention according to approved policy. Separate operational metadata from content.
- Health probes, admission control, deadlines, graceful degradation, per-provider circuit breakers, exponential retry outside live media when safe, and fallback staff route. Track alerts for line down, failed bookings, SMS delay, queue buildup, storage error and quota exhaustion.

## 12. Cost and capacity planning

Do not confuse open-source licensing with zero operating cost. A paid cloud deployment incurs PSTN/SIP and transfer legs, SMS segments, STT audio seconds, LLM tokens, TTS audio/text tokens or characters, storage, database, cache, compute, monitoring, egress and support. Get Bangladesh provider quotes before budgeting; current prices and quotas are linked below rather than assumed.

Example workload for sizing only (not forecast): 100 calls/day × 3 min × 30 days = 9,000 call minutes/month. If 40% result in one confirmed booking, there are 1,200 SMS messages before multipart segments/retries. STT billing may be close to full call length if streamed continuously; VAD and vendor billing rules affect billed duration. TTS only bills generated output according to its pricing model. Record actual usage and estimate from staging traces.

```text
Monthly cost = SIP number/channel rental + billed call/transfer minutes
             + billed STT minutes × STT rate
             + LLM input/output token charges
             + TTS token/character/audio charges
             + billed SMS segments × SMS rate
             + hosting + database + cache + storage + egress + monitoring/support
```

Illustrative recording footprint: uncompressed two-channel PCM16 at 8 kHz = 32,000 bytes/s or ~1.92 MB/min (decimal). At 9,000 minutes/month, ~17.28 GB/month or ~207.36 GB for 12 months before compression, replication, backups and metadata. Calculate against measured codec and retention.

Capacity: 500 simultaneous 3-minute calls means ~167 call completions/minute at steady saturation (simple sizing assumption), not 500 calls/month. Size by active audio streams, STT/TTS quotas, LLM tokens/sec, SIP channels/transfer legs, network/worker capacity and DB locks. Use actual peak/arrival distributions and test. Track cost per call and successful booking; put budgets/alerts and per-tenant quotas in hosted deployment. Commercial metering/pricing plan is unresolved by the SRS.

## 13. Decisions and open issues before production

| Issue | Proposed starting decision | Confirmation needed |
|---|---|---|
| Bengali vendor | Google STT + Gemini-TTS; Azure TTS comparator | Measured phone-audio accuracy and latency, approved data terms |
| Phone number | LAN SIP first, local authorized trunk for pilot | Existing number forwarding vs new DID, concurrency, fallback |
| Payments | Booking only | Hospital agreement; payments out of v1 |
| Recording | Disclose, configurable retention default 12 months | Consent/refusal policy, law, data regions and deletion |
| HMS | Platform queue authoritative for standalone pilot | Existing HMS integration and conflict policy before real bookings |
| Pricing | Meter usage for operational analysis, defer billing | Per-call/minute/month commercial plan |
| Dashboard language | English labels, Bangla data | Staff need for full Bangla UI |
| Booking rules | Temporary holds + explicit confirmation | Cancellation/reorder semantics, arrival time, expiry and number reuse |
| Identity | Multi-tenant database with RLS and roles | Staff privileges, phone verification and patient disclosure policy |
| Call outcome taxonomy | Separate intent/outcome/escalated/handled fields | Exact display tag definitions and complaint handling |

No actual vendor benchmarks, account credentials, hospital schedules, legal approvals, number allocation or provider quotes were available in the SRS. The technology selections and additional engineering mechanisms are recommendations; production readiness is conditional on resolving these items.

## 14. First implementation milestone

**Start with:** Python/FastAPI + PostgreSQL + Docker Compose + Asterisk test SIP + mock adapters, with a parallel speech spike. Add faster-whisper, Ollama and eSpeak for local calls; switch to approved paid Google/Azure adapters when ready. React dashboard follows the booking API contract. Avoid starting with UI polish, a vector database or custom model training.

First coding session deliverables:

1. Initialize monorepo, `.env.example`, README, Docker Compose, pytest and CI skeleton.
2. Create initial tenant, doctor, department, schedule and session schema/migrations; seed two fake hospitals.
3. Implement and test availability plus atomic booking-hold/confirmation service with text-based inputs.
4. Define adapter protocols with fakes for STT, LLM, TTS, SMS and recording; keep live provider SDKs out of booking logic.
5. Run a small local SIP/audio proof of concept and collect baseline voice metrics in a separate spike.

First acceptance demo: synthetic patient requests a serial through a Bangla text harness, receives a correct read-back, explicitly confirms, gets a unique committed serial, and sees the mock SMS and call record. Concurrent text bookings and tenant tests must pass. Next milestone adds actual speech and the test softphone. This is an incremental engineering demo, not the complete v1.

## 15. References and verification links

SRS is the requirements authority. External documentation checked 5 December 2026 for provider feasibility; listed features are not measured benchmarks. Model availability, rates, legal authorization and terms should be rechecked during procurement.

- Uploaded SRS, pp. 1–18: scope, FR-1 through FR-7, interfaces, NFR-1 through NFR-13, entities, use cases, acceptance, open issues and traceability.
- [Google STT V2 supported languages and regions](https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages) — `bn-BD` region/model combinations.
- [Google STT Chirp 3](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3) — recognition method caveats.
- [Google Gemini-TTS documentation](https://docs.cloud.google.com/text-to-speech/docs/gemini-tts) — Bangladesh Bangla and streaming semantics.
- [Google Chirp 3 HD voices](https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd) — `bn-IN` voice option.
- [Azure Speech languages and voices](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support) — `bn-BD` neural voices.
- [Gemini API pricing and tier data-use distinctions](https://ai.google.dev/gemini-api/docs/pricing); [Gemini API documentation](https://ai.google.dev/gemini-api/docs/get-started).
- [Google STT pricing](https://cloud.google.com/speech-to-text/pricing); [Google TTS pricing](https://cloud.google.com/text-to-speech/pricing); [Google TTS quotas](https://docs.cloud.google.com/text-to-speech/quotas).
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — local ASR, streaming wrappers.
- [Ollama Qwen3 models](https://ollama.com/library/qwen3) — local candidate.
- [eSpeak NG languages](https://github.com/espeak-ng/espeak-ng/blob/master/docs/languages.md) — Bengali support.
- [MMS Bengali model and license](https://huggingface.co/facebook/mms-tts-ben/tree/main) — noncommercial restriction.
- [Asterisk media WebSocket driver](https://docs.asterisk.org/Configuration/Channel-Drivers/WebSocket/) — media integration.
- [Amber IT telephony](https://www.amberit.com.bd/iptsp); [Brilliant PBX](https://pbx.brilliant.com.bd/) — carrier procurement candidates.
- [MiMSMS API documentation](https://v2.smsapi.bd/); [Osel Soft](https://oselsoft.com/) — SMS procurement candidates.
- [BTRC licensing portal](https://lims.btrc.gov.bd/) — verify current license status and applicable rules with counsel/provider.
