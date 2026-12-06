# Build log

## Initial archive — baseline, not completed phases
- Created loopback-only synthetic prototype and optional local adapters; default does not call any AI provider or SMS service.
- Executed `python -m pytest -q` in Python 3.13 with installed FastAPI/SQLAlchemy/httpx/pytest: 7 passed. Tested SQLite file-backed DB including two parallel call bookings, cancellation, repeat confirmation, cross-tenant query, medical refusal, expiry, capacity, unknown intent and disabled audio.
- Python 3.12 recommended for user environment (Docker base); not executed here. PostgreSQL, Docker build, browser, Whisper, Ollama, eSpeak, Asterisk and GPU were not runtime-tested here. No audio quality or latency measurements. No real calls, data or SMS.
- Initial archive does not complete Phase 0 or any later phase; start with Phase 0 validation, then proceed sequentially. See PROTOTYPE_SCOPE.md.

## Phase 00 — Requirements and preparation

**Gate status as of 2026-12-06 — conditional.** Baseline tests, SQLite initialization, seven-turn ASGI replay and OpenAPI inspection passed. The sandbox denied loopback TCP and Unix socket binds. Docker/Compose was unavailable and PostgreSQL connections were denied. The real HTTP, browser and PostgreSQL gates remain pending.

### Changes and decisions

- Reviewed `AGENTS.md` and its identical `Agent.md` copy, the 18-page SRS and both diagrams, the full original roadmap, prior scope/build log, the Phase 00 spec, starter code, tests and Compose/Docker settings. The [traceability matrix](PHASE_00_TRACEABILITY.md) covers 48 FRs, 13 NFRs and the additional priorities and use cases in §§4 and 7. The [decision register](PHASE_00_DECISIONS.md) records eight proposed rules and their open approvals. The [scope](PROTOTYPE_SCOPE.md) now reflects the active free-first profile and observed coverage.
- Added `.github/workflows/phase00-tests.yml` with manual dispatch and two Python 3.12 jobs. The offline test phase uses SQLite and mock/rule providers. The PostgreSQL job uses a PostgreSQL 16 service bound to loopback on the job runner. Dependency bootstrap needs package access in hosted CI. No hosted workflow was dispatched or configured.
- Added `tests/conftest.py` to run the existing suite against PostgreSQL on explicit opt-in. It requires a disposable loopback database, gives each test an isolated schema and drops that schema afterward. `tests/test_demo.py` now checks the exact SMS count after duplicate confirmation. `scripts/verify_phase00.py` replays the README demo on fresh SQLite through ASGI by default or a fresh loopback API over HTTP.
- `git status --short --branch` returned `fatal: not a git repository (or any of the parent directories): .git`. Application code, requirements, Compose and original requirements/roadmap files were preserved. The existing `.local/demo.db` SHA-256 remained `21e06e6f5821ad1e8657d2ad6fdf1b49d892897403469945ec402bfc47f7411a`.

### Local evidence

- Bare `python --version` was 3.14.9. `conda run -n hospital-agent python --version` was **3.12.16**. The existing environment returned `7 passed, 1 warning in 0.37s` before changes and used pytest 9.1.1, while `requirements-dev.txt` pins 9.0.2.
- Created a clean Python 3.12.16 venv in temporary storage and reconstructed a wheel directory from locally cached pip downloads. The following install succeeded without index access, including pytest 9.0.2 and psycopg 3.3.9 with its binary extra. `python -m pip check` returned `No broken requirements found.`

  ```bash
  "$HOME/miniconda3/envs/hospital-agent/bin/python" -m venv /tmp/bha-phase00-deps.UC49kNWz/venv
  source /tmp/bha-phase00-deps.UC49kNWz/venv/bin/activate
  python -m pip --disable-pip-version-check --no-cache-dir install --no-index --find-links /tmp/bha-phase00-deps.UC49kNWz/wheels -r requirements-dev.txt
  python -m pip check
  export STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules
  python -m pytest -q
  python -m scripts.verify_phase00
  ```

- The clean environment baseline before changes was `7 passed, 1 warning in 1.19s`. After changes it was `7 passed, 1 warning in 0.16s`. The warning is a Starlette TestClient deprecation for AnyIO's `anyio.abc.BlockingPortal` alias. The suite covers pre-confirmation, replay, cancellation, parallel allocation, demo tenant filters, refusal/handling, expiry, capacity and disabled audio.
- Uvicorn completed application startup with a fresh SQLite DB, then attempted the bind and exited with status 1. Exact start command and bind outcome follow.

  ```bash
  env DATABASE_URL=sqlite:////tmp/bha-phase00.6FUJYSns/demo.db STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules "$HOME/miniconda3/envs/hospital-agent/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  # Application startup complete.
  # [Errno 1] error while attempting to bind on address ('127.0.0.1', 8000): [errno 1] operation not permitted
  ```

- `python -m scripts.verify_phase00` used FastAPI TestClient with a second fresh SQLite DB. It returned HTTP 200 in-process for health, HTML, Swagger HTML, OpenAPI, call start and all seven turns. Turn sequence was `doctor/OPEN → slot/OPEN → name/OPEN → age/OPEN → phone/OPEN → confirm/OPEN → done/BOOKED`. Read-back showed sample doctor ডা. নমুনা রহমান, appointment 2026-12-07 10:00 in Dhaka, fee 500 taka and provisional serial 1. Before `হ্যাঁ` there were zero booking/SMS rows. After it there was one booking (serial 1), one `SIMULATED` SMS row and 15 timestamped transcript entries. The same call lookup as `demo-b` returned 404, and that tenant's bookings list was empty.
- OpenAPI 3.1.0 exposed nine paths and ten operations. These were `GET /`, `GET /health`, `GET/POST /api/calls`, `GET /api/calls/{cid}`, `POST /api/calls/{cid}/turn`, `POST /api/calls/{cid}/audio`, `POST /api/calls/{cid}/handled`, `GET /api/bookings` and `GET /api/sms`. The text body schema specifies 1–500 characters. The optional tenant selector is a header parameter, and there is no OpenAPI security scheme. Inspection was in-process, without browser rendering.
- `docker compose config -q` returned `zsh:1: command not found: docker`. No Docker, `psql` or `pg_isready` executable was on PATH. Offline YAML parsing with ruamel.yaml and configuration assertions passed for Compose and workflow. Checked PostgreSQL 16, both Compose loopback port mappings, database health check, API dependency/DSN, named volume and Python 3.12 Docker base. SQLAlchemy generated PostgreSQL DDL for all nine tables offline. These checks establish static configuration only.
- Local psycopg connection attempts to `127.0.0.1:5432` and `:5433` failed with `Operation not permitted`. `env -u TEST_POSTGRES_URL python -m pytest -q --postgres` exited with the expected missing-URL error. `TEST_POSTGRES_URL=postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital python -m pytest -q --postgres -x --tb=short` stopped at the first fixture setup with `OperationalError` on connect. No PostgreSQL test reached schema creation or a booking assertion. Compose validation with the CLI, container startup, CI runner execution, browser behavior, speech and SIP remain unverified.

### Manual acceptance checklist

- [x] Run the offline suite and inspect OpenAPI and all seven turns in-process.
- [ ] Run the same demo through real loopback HTTP. In a Python 3.12 environment with the project's dev dependencies installed, run the following in terminal one. Use an existing local wheel directory with `--no-index --find-links` if package network access is unavailable.

  ```bash
  python -m pip install -r requirements-dev.txt
  python -m pip check
  python -m pytest -q
  phase00_demo_dir=$(mktemp -d)
  DATABASE_URL="sqlite:///$phase00_demo_dir/demo.db" STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```

  In terminal two, run `python -m scripts.verify_phase00 --http`. Open `http://127.0.0.1:8000/` and `/docs`. For the visual walk-through, start a new call and compare booking/SMS counts before and after the README turns. View the transcript, create a second call with `অভিযোগ`, and check that Mark handled reduces the open count. Stop Uvicorn before starting Compose.

- [ ] On a host with Docker and a loopback-capable runtime, run the following against a disposable Compose project with the needed images available. Authorize any installation, external downloads or CI operation separately.

  ```bash
  docker compose version
  docker compose -p hospital-phase00 config -q
  docker compose -p hospital-phase00 up -d --build --wait
  docker compose -p hospital-phase00 ps
  docker compose -p hospital-phase00 exec -T db psql -U demo -d hospital -c 'SELECT version();'
  STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules TEST_POSTGRES_URL=postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital python -m pytest -q --postgres
  python -m scripts.verify_phase00 --http
  docker compose -p hospital-phase00 down
  ```

  The database user needs permission to create and drop test schemas. The smoke script needs empty booking/SMS lists, so run it once on a fresh Compose project/data volume. `down` retains the volume. Use a new disposable project name for a fresh repeat. Record actual outputs before closing the gate.

- [ ] Review decisions and the uncovered Must backlog. Review Phase 00 before authorizing Phase 01. That phase needs a synthetic Bangla corpus, a benchmark plan, available local speech tools with version/license records and separately authorized setup for any missing dependencies or media tools.

## Phase 01 — Free local AI and audio feasibility

**Gate status as of 2026-12-06 — conditional.** The offline suite, synthetic text demo and injected audio path passed. A real enabled audio upload and all model, speech, VRAM and listening measurements remain pending. [Detailed results, licenses and manual checklist](voice-benchmark.md).

- Re-read the Phase 01 spec, the project instructions and SRS/roadmap context. `git status --short --branch` still reported no Git repository. The SRS and roadmap hashes matched the pre-change values. The existing `.local/demo.db` SHA-256 remained `6bfd986f59fb7a34dc8ec77132147cf2163c80a32359b001feda3c2faae0a582` during Phase 01.
- Changed `app/main.py`, `app/dialogue.py`, `app/providers/local.py` and `.env.example`. Added `app/audio.py`, `app/bangla.py`, `app/intent.py`, `app/providers/config.py` and `app/providers/whisper_worker.py`. Mock and rules remain the default. Explicitly enabled ASR uses a killable per-upload process and local weights only. Ollama uses a local Qwen3 allowlist, schema validation and bounded generation. eSpeak uses a timed subprocess. Audio recognition may change dialogue state, and a recognized affirmative requires typed confirmation in this lab.
- Added `fixtures/voice/cases.json`, two deterministic PCM16 control WAVs, the `scripts/voice_fixtures.py` corpus generator, `scripts/evaluate_voice.py` and `tests/test_voice.py`. Updated `tests/conftest.py` to use mock/rule providers explicitly and updated README, prototype scope and traceability. No system installation, weight download or external AI request was performed.
- On the existing clean Python 3.12.16 venv, `python -m pytest -q` was **7 passed** before changes. The Phase 01 suite passed **41 tests** with the prior Starlette/AnyIO warning. `python -m pip check` found no broken requirements. `python -m scripts.verify_phase00` passed in process and confirmed the booking/transcript/SMS results using DD/MM/YYYY in the availability and confirmation prompts.
- `python -m scripts.voice_fixtures --controls-only --out fixtures/voice` generated the two repeatable controls. `python -m scripts.voice_fixtures` exited 2 because eSpeak NG was unavailable. Speech WAVs still need generation. The built-in macOS speech probe produced zero frames and was discarded.
- `python -m scripts.evaluate_voice --stage rules --repeat 100 --out .local/phase01-rules.json` measured 1500/1600 correct (15/16 unique cases), p50 0.00425 ms and p90 0.00687 ms. The one unique miss was a negated phrase classified as an initial booking intent. Mixed or negated confirmations were rejected by the separate confirmation guard.
- `python -m scripts.evaluate_voice --fixtures fixtures/voice --repeat 1 --out .local/phase01-local.json` exited 2. Whisper/CTranslate2 and the local model were absent, the loopback Ollama inventory request failed, eSpeak NG was absent, and the upload stage stopped at Whisper preflight. `WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16 python -m scripts.evaluate_voice --stage stt --fixtures fixtures/voice --repeat 1 --out .local/phase01-cuda.json` also exited 2 on the missing speech dependency. System Profiler reported Apple M4 with 16 GB unified memory. No NVIDIA CUDA runtime or `nvidia-smi` was available. Qwen3 8B remained deferred. No test-double output was used as a provider measurement.
- Next gate is an equipped local host with pre-provisioned speech dependencies and weights. Generate the speech WAVs, run CPU ASR, Qwen3 4B, eSpeak and the enabled upload check, then perform native-speaker listening. Use an NVIDIA host separately for CUDA and VRAM. Return to Phase 01 review before authorizing further work.

### Phase 01 follow-up — provisioned Mac M4

- The operator installed eSpeak NG 1.52.0, Ollama 0.40.21 and the Python voice requirements, downloaded multilingual Whisper small and Qwen3 4B, and generated all 34 synthetic WAVs. The first Whisper command downloaded into Hugging Face's cache because the shell interpreted `--local-dir` on its own line. Linked the existing snapshot `536b0662742c02347bc0e980a01041f333bce120` at the ignored path `.local/models/faster-whisper-small`. No second download was required.
- With the snapshot visible, the actual decoder error was `TypeError: open() got an unexpected keyword argument 'metadata_errors'` in faster-whisper 1.2.1 with PyAV 19.0.2. Updated `app/providers/whisper_worker.py` to decode PCM16 explicitly, resample with PyAV to a mono 16 kHz float array, and pass the array to Whisper. Disabled ONNX Runtime telemetry before inference. Added a resampling regression check in `tests/test_voice.py`. Updated `scripts/evaluate_voice.py` to distinguish a valid reply WAV from a failed dialogue outcome.
- `conda run -n hospital-agent python -m pytest -q` returned **42 passed, one warning**. The base environment without voice packages returned **41 passed, one skip, one warning**. The skip is the optional decoder regression test. The follow-up preserved the pre-run hash of the persistent demo DB, `220dab4a4bae85c1816ceb6575ea93b5ae1021e379870c4233b355f39cebae6b`.
- `python -m scripts.evaluate_voice --stage upload --out .local/phase01-upload.json` returned HTTP 200 and a valid PCM16 reply from actual providers. Whisper returned `शिदिए बुख़ोड़ेटा` for the clean synthetic booking WAV. The state stayed at `intent`, so the semantic check remained incomplete with exit 2.
- The operator's `python -m scripts.evaluate_voice --stage tts --repeat 1 --out .local/phase01-espeak.json` produced eight WAVs, p50 11.05 ms and p90 12.06 ms. Formal listening scores were not collected.
- The operator's `OLLAMA_MODEL=qwen3:4b python -m scripts.evaluate_voice --stage ollama --repeat 1 --out .local/phase01-qwen4b.json` measured **11/16** correct, p50 527.71 ms and p90 752.33 ms. The local GGUF reports Q4_K_M and digest `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`. `ollama ps` reported 3.2 GB at 100% GPU, context 4096. Peak VRAM and Qwen3 8B were unmeasured. The default remains rules.
- `conda run -n hospital-agent --no-capture-output python -m scripts.evaluate_voice --stage stt --repeat 1 --out .local/phase01-cpu.json` completed with exit 0, all 34 calls returned, and zero provider errors. Clean 16 kHz yielded WER 245.8%, CER 205.1%, exact entities 0/6, confirmation 2/4 and cold latency p50 25.13 s / p90 30.10 s. Noisy 8 kHz yielded WER 128.8%, CER 141.8%, exact entities 0/6, confirmation 2/4 and cold p50 35.29 s / p90 40.07 s. No false affirmatives and no silence/noise-only false positives in this small set. Phase 01 remains conditional on useful booking recognition and listening review. Compare an independent consent-free synthetic Bangla voice before drawing broader STT conclusions.

### Phase 01 follow-up — local audio upload formats

- The local page now sends format-neutral audio uploads to the existing call audio endpoint. It accepts common formats including M4A/AAC, MP3, FLAC, Ogg/Opus, WebM, AIFF and WAV through the installed PyAV decoder. The legacy PCM16 WAV request field is still accepted. The decoding subprocess receives only uploaded bytes, applies media-container and protocol allowlists, and limits audio to 30 decoded seconds. The browser keeps its 2 MB file limit.
- `conda run -n hospital-agent python -m pytest -q` returned 43 passed and one existing warning. The base environment returned 41 passed and two optional audio tests skipped. `conda run -n hospital-agent python -m scripts.verify_phase00` passed. The inline JavaScript passed `node --check`. Decoder probes ran on synthetic WAV, M4A/AAC, MP3, FLAC, Ogg, WebM and AIFF.
- With actual local Whisper and eSpeak enabled, a synthetic M4A upload through ASGI returned HTTP 200 and a valid reply WAV. Invalid input returned HTTP 400. Whisper again missed the synthetic booking intent, so the Phase 01 recognition gate remains conditional. The checks used a temporary synthetic DB.

### Phase 01 follow-up — unresponsive call simulator

- The page previously used one busy flag for both staff preview refreshes and caller actions. A stalled preview could make the Send and Start buttons silently ignore clicks. Detached staff preview loading from the call controls. The first text or audio submission starts a call if needed. Pending turns show status and temporarily disable conflicting actions. Network errors explain how to reconnect and preserve unsent text. The demo page uses `Cache-Control: no-store`.
- Validated the shipped page script in Node with a deliberately stalled preview, text submission, network error and recovery, and an audio response. Verified that a completed call allows a new turn to start a fresh call. `conda run -n hospital-agent python -m pytest -q` returned 43 passed and the existing warning. `conda run -n hospital-agent python -m scripts.verify_phase00` passed.
- On a disposable copy of the existing SQLite demo, an ASGI request with real Whisper and eSpeak enabled sent the Bangla booking text successfully and reached doctor selection. A synthetic silence upload returned HTTP 200 and a valid reply WAV. The original DB was preserved. This session's sandbox refused the Uvicorn loopback bind, so the full browser-to-server path remains to be confirmed from the Mac's Terminal.

### Phase 01 follow-up — transcription quality triage

- Reproduced poor Bangla recognition using the cached Whisper small snapshot with the bundled synthetic booking phrase. CPU int8 and float32 each returned zero exact matches, with normalized WER 100% and 125%, respectively. The user described poor results on a separate recording that was not available for inspection.
- Compared the current decoder, greedy decoding with fallback disabled, and a generic Bengali script prompt on three eSpeak clips (booking, information and doctor name). None produced a correct transcript or matched the doctor entity. Retained the existing settings. These are synthetic diagnostic tests.
- Added `--clip` and `--reference` to the STT evaluator for local, single-recording comparison without call state. It uses the same decoder and worker as the upload route. Model preflight now recognizes both published CTranslate2 vocabulary filenames so an approved large-v3-turbo snapshot can be selected without changing the app's default.
- `conda run -n hospital-agent python -m pytest -q` returned 46 passed and one existing warning. The base environment returned 44 passed, two optional skips and one warning. The installed small model was the only local STT model examined. The 1.62 GB large-v3-turbo download and its benchmark remain pending authorization.

### Phase 01 follow-up — approved large-v3-turbo installation attempt

- The user authorized the 1.62 GB Dropbox CTranslate2 Whisper large-v3-turbo download. With approximately 72 GiB available, the Hugging Face CLI returned `Error: Local entry not found. [Errno 8] nodename nor servname provided, or not known`. An independent `curl -I` returned `Could not resolve host: huggingface.co`. No model weights arrived and no app configuration was switched.
- The benchmark guide contains the exact pinned download command for a network-capable Mac Terminal. After provisioning revision `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf`, run the single-clip comparison locally. Accuracy and latency for this candidate remain unmeasured.

### Phase 01 follow-up — Turbo comparison

- Confirmed the operator's local Turbo installation and ran the same clean synthetic booking clip used for Small. `WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_TIMEOUT_S=120 WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 python -m scripts.evaluate_voice --stage stt --clip .local/voice-fixtures/clean/booking.wav --reference 'সিরিয়াল বুক করতে চাই' --repeat 1 --out .local/phase01-turbo-booking.json` completed successfully. Turbo emitted `ইরিগ করো করাাা.`, WER 100%, CER 72.2%, exact text 0/1, and 11.86 s cold latency. This is one synthetic-voice result. The user's recording was not inspected.
- Next model candidate is AI4Bharat Bengali IndicConformer, using the MIT-labeled int8 ONNX export (138 MB model file). Scope remains local benchmarking before integration. No candidate model was downloaded and no app setting was changed in this follow-up.

### Phase 01 follow-up — Bengali IndicConformer comparison

- On approval, attempted to fetch the public 138 MB int8 model and its config/vocabulary from the pinned OpenVoiceOS revision `46053d8f1c1b1ed12eb1b34f3f7ccf8512fb08b1`. The managed session could not resolve Hugging Face or PyPI. The IndicConformer preflight exited 2 and recorded a blocked status. The model and optional `onnx-asr` package were still absent at the last check.
- Added a benchmark-only CPU worker in `scripts/indicconformer.py` and `--indicconformer-dir` and repeatable `--case` options to the existing evaluator. Real IndicConformer inference remains unverified. Offline tests with doubles validate local model arguments and mono PCM input. `python -m pytest -q` returned 48 passed in the voice environment and 46 passed with two optional skips in the base environment, with the existing warning in each.
- Ran Turbo against the booking phrase, doctor name, date and phone number in clean and 8 kHz noise variants. All eight returned, with zero correct exact transcripts. In clean audio it matched 0/3 critical fields, WER 126.1% and cold p50/p90 14.71/23.72 s. In noisy audio it matched 0/3, WER 134.8% and cold p50/p90 19.74/23.86 s. The report is `.local/phase01-turbo-comparison.json`. The corpus uses one synthesized voice, so this does not establish performance on native callers. The benchmark guide has the exact Mac Terminal setup and comparison commands.
- After the operator installed the snapshot and onnx-asr 0.12.0, the real IndicConformer int8 CPU comparison completed via `python -m scripts.evaluate_voice --stage stt --indicconformer-dir .local/models/bengali-indicconformer --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-indicconformer-comparison.json`. All eight input hashes matched the Turbo run. No missing WAVs or provider errors. Weight SHA-256 `800f1dd216bc85ebd0ab9b18f35e83d34665b61f24db382683a68616922bf753`, ONNX Runtime 1.32.0. Clean WER/CER 47.8%/35.8% and p50/p90 0.508/0.522 s. Noisy WER/CER 56.5%/44.0% and p50/p90 0.525/0.554 s. Exact entities were 0/3 per profile and the booking phrase was missed in both. Phase 01 remains conditional. The app's STT settings were not changed.
