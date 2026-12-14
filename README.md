# Bangla AI Hospital Voice Agent — free local prototype

A synthetic-data starting point based on the supplied SRS. Run the booking flow locally before integrating speech and telephony. This is **not a clinical assistant or a deployable hospital service**. Do not enter real patient data, expose the API publicly, or use the demo to book real appointments.

Phases 00 and 01 have been run; the Phase 01 speech gate remains conditional. The current PC is reported to have 16 GB RAM and an RTX 4070 SUPER (12 GB VRAM). The audit saw the GPU on PCI but `nvidia-smi` failed in its environment; verify the driver and CUDA on the host. Previous Mac results are not Linux/GPU benchmarks. See [Linux run instructions](howtorun.md) and [phase prompts](CODEX_PROMPTS.md).

## 1. Quick start on Ubuntu

Use Python 3.12 (Conda or venv) and run commands from this folder. The default profile requires no model downloads, API keys, Docker, GPU or paid services.

```bash
conda create -n hospital-agent python=3.12 -y
conda activate hospital-agent
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

If using venv instead: `python3.12 -m venv .venv && source .venv/bin/activate`, then install and run the same commands. Open http://127.0.0.1:8000 (UI), http://127.0.0.1:8000/docs (API). The default SQLite database is `.local/demo.db`. The simulator adds missing sessions for the two demo doctors for the next two Dhaka dates at startup and during availability checks. Bookings retain their original dates and serials.

### First demonstration
Start a new call, then send these as separate turns:

```text
সিরিয়াল বুক করতে চাই
১
১
নমুনা রোগী
২৫
01000000000
হ্যাঁ
```

After the phone number, inspect Bookings and SMS: both should be empty until `হ্যাঁ` (if there are prior bookings, the counts should not change). After confirmation, a booking and simulated SMS appear, with transcript. Try `না` instead to cancel; try `অভিযোগ` or `ওষুধ` in a new call to see escalation. The SQLite simulator uses Demo Hospital A. No actual SMS goes out. Dates and IDs in the UI are synthetic. Some Bengali spoken number forms are normalized; use digits for the basic walkthrough and do not assume comprehensive speech coverage.

### Secured PostgreSQL and local Keycloak

The Phase 02 profile uses a fresh database, Alembic migrations and signed staff identities. Follow the [Phase 02 setup and acceptance guide](docs/PHASE_02_LOCAL.md) for the exact commands. Keep the SQLite demo and its existing history separate. Compose ports are loopback only.

## 2. Optional free speech and LLM (after smoke test)

Run on a local host with the optional speech dependencies, an existing Whisper small snapshot and eSpeak NG installed. See the [Phase 01 benchmark and setup guide](docs/voice-benchmark.md) for separately authorized provisioning, offline fixture generation, model versions and evaluation commands.

```bash
phase01_demo_dir=$(mktemp -d)
DATABASE_URL="sqlite:///$phase01_demo_dir/demo.db" \
  STT_BACKEND=whisper TTS_BACKEND=espeak INTENT_BACKEND=rules \
  WHISPER_MODEL_DIR=.local/models/faster-whisper-small \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Whisper reads the local snapshot with offline mode enabled and uses CPU/int8 by default. CUDA can be tested with `WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16` after checking the driver and compatible runtime libraries. GPU availability and recognition quality are not yet verified on this PC. Select **Send audio** to upload synthetic M4A, MP3, AAC, FLAC, Ogg/Opus, WebM, AIFF, or WAV. Each turn allows up to 30 seconds of audio and 2 MB in the UI. The available formats depend on the local decoder. When eSpeak succeeds, the reply includes a Bengali WAV. Enter the final affirmative confirmation in the text form. Optional Ollama classification expects a local Qwen3 tag at a literal loopback address and a cloud-disabled daemon. Streaming, SIP and microphone capture remain outside this demo.

### Phase 04 local voice lab

The [Phase 04 runbook](docs/PHASE_04_LOCAL.md) covers the synthetic AudioSocket harness, measured speech limitations and local Asterisk setup. The live SIP acceptance is still open.

The opt-in browser voice demo streams 16 kHz audio to local Whisper and plays replies with eSpeak or a provisioned local Piper voice. It keeps synthetic text history and does not save microphone recordings. See the [browser voice startup commands](howtorun.md#browser-microphone-conversation).

## 3. Repository map

```text
AGENTS.md / Agent.md            Codex instructions (same content)
CODEX_PROMPTS.md                all copy/paste phase prompts
codex/phases/                   individual detailed phase tasks
app/db.py                       schema, DB transactions, synthetic seed
app/booking.py                  holds, confirmation, atomic mock SMS
app/dialogue.py                 guided Bengali conversation
app/providers/local.py          optional local speech/intent adapters
app/main.py                     REST API and demo UI
app/static/index.html           small dependency-free browser harness
tests/                          SQLite smoke/regression tests
compose.yaml / Dockerfile       local PostgreSQL and API option
docs/SRS.pdf                    supplied requirements (unchanged)
docs/ROADMAP.md                 supplied previous plan (unchanged)
docs/PROTOTYPE_SCOPE.md         actual scope vs planned scope
docs/BUILD_LOG.md               verification and phase handoff
```

## 4. Implementing with Codex

Open this folder in your Codex coding session. Codex recognizes root `AGENTS.md`; `Agent.md` is the requested duplicate (keep both synchronized). Open `CODEX_PROMPTS.md` and use the Phase 01 Linux/NVIDIA follow-up first to assess the unresolved speech gate on this PC. Review its results, then explicitly choose the next phase; Phase 02 can be requested independently without implying speech acceptance. Review each phase before authorizing another. Phases 06–09 distinguish free local verification from optional paid implementation. No phase automatically authorizes cloud costs or public deployment.

## 5. Known issues / next steps

Read `docs/PROTOTYPE_SCOPE.md` before use. Hold expiry/cancel capacity reclaim, authenticated tenant isolation, production migrations, proper patient IDs, full dashboard, SIP/recordings, language benchmarks, model licensing review and all SRS production NFRs remain open. Single-node smoke tests are not a performance benchmark. No full hospital pilot until free local acceptance and explicit decision to proceed with hosted profile.
