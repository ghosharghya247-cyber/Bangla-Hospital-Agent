# Run the Bangla hospital prototype on Linux

Use Ubuntu/Linux, Python 3.12 and fabricated data only. The default text demo runs locally without a GPU, models, Docker or paid services. It is not a hospital service. For the current PC, the reported hardware is 16 GB RAM and an RTX 4070 SUPER with 12 GB VRAM; actual GPU access must be checked on the host.

To try the microphone on this PC, start with [Browser microphone conversation](#browser-microphone-conversation). The tested setup uses the existing Conda environment and local models on CPU.

## 1. Prepare the environment

```bash
cd /home/arghya/Bangla-Hospital-Agent
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
```

Alternatively, activate an existing Python 3.12 Conda environment and install the same development requirements. Dependency installation needs package access; the agent must obtain permission before system software or large model downloads. Do not use `sudo` for Python dependencies.

## 2. Check the text prototype

```bash
python -m pytest -q
python -m scripts.verify_phase00
```

The smoke script runs in-process with a fresh synthetic SQLite database. If either command stalls or fails, record the output and investigate; do not assume it passed. In a terminal that remains open, start the demo:

```bash
DATABASE_URL=sqlite:///./.local/demo.db STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 and send these as separate turns:

```text
সিরিয়াল বুক করতে চাই
১
১
নমুনা রোগী
২৫
01000000000
হ্যাঁ
```

A synthetic booking and simulated SMS should appear only after typed confirmation. The SQLite simulator uses Demo Hospital A and refreshes its two demo doctors’ upcoming dates at startup and when checking availability. Keep using the existing database to retain your booking history. Stop with Ctrl+C.

## 3. Check NVIDIA access

In a normal host terminal, run:

```bash
lspci | grep -i nvidia
nvidia-smi
```

PCI detection only shows that the device is visible. `nvidia-smi` must work and the installed CTranslate2/faster-whisper build must be compatible with the NVIDIA driver and its required CUDA libraries before CUDA transcription can run. If it fails, diagnose the host driver and library setup separately; an error inside a sandbox alone does not prove a host failure. Do not install drivers or system software as part of a phase without explicit authorization. A successful `nvidia-smi` alone does not prove inference works.

## 4. Optional local speech

### Browser microphone conversation

This setup uses Bengali-tuned Whisper Medium for microphone input, local Qwen3 for unclear doctor choices, and Piper for spoken replies.

**Terminal 1.** If Ollama is already listening on `11435`, leave it running. Otherwise start it with your user model cache. The system service on `11434` uses a separate cache, so plain `ollama list` can show an empty list.

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11435 \
OLLAMA_MODELS=/home/arghya/.ollama/models ollama serve
```

**Terminal 2.** Check which models are available. If the list has no `qwen3:4b`, pull it once with the second command.

```bash
OLLAMA_HOST=127.0.0.1:11435 ollama list
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3:4b
```

If the model has been idle, you can load it before the first call. This request contains only the model name.

```bash
curl --max-time 110 -fsS http://127.0.0.1:11435/api/generate \
  -H 'Content-Type: application/json' \
  --data '{"model":"qwen3:4b","stream":false,"keep_alive":"15m"}'
```

Stop any old website with **Ctrl+C** in its terminal. Run the website in terminal 2.

```bash
cd /home/arghya/Bangla-Hospital-Agent
conda activate hospital-agent
PYTHONPATH=.local/piper-runtime \
BROWSER_PIPER_MODEL=.local/models/piper-bn/bn_BD-google-medium.onnx \
INTENT_BACKEND=ollama OLLAMA_MODEL=qwen3:4b \
OLLAMA_URL=http://127.0.0.1:11435 OLLAMA_TIMEOUT_S=60 \
WHISPER_MODEL_DIR=.local/models/bengali-whisper-medium-ct2 \
WHISPER_WITHOUT_TIMESTAMPS=1 BROWSER_VOICE=1 \
WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 \
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  --no-proxy-headers --ws-max-size 2048 --ws-max-queue 16
```

1. Open or refresh [127.0.0.1:8000](http://127.0.0.1:8000). Select **Start voice conversation** and allow microphone access.
2. Wait for **Listening…**, then say “আমি ডাক্তার নমুনা রহমান এর সিরিয়াল নিতে চাই” to go directly to dates. After the agent lists the doctors, say the full name, “তালিকার নম্বর হল এক”, or “দ্বিতীয় যে ডাক্তার বললেন উনার কাছে যাব”. **Transcribing locally…** may last several seconds on CPU.
3. Use **Type this turn** while the bot is listening if it mishears a name or number. For the demo, choose date `১` and use `নমুনা রোগী` and `২৫` for name and age. The agent then reads back the appointment for confirmation.
4. Check every detail in the read-back. Use **Confirm booking** after playback if the details are right, or **Cancel booking** if they are wrong. The app saves the demo booking and simulated SMS in SQLite, then ends the call after the spoken goodbye.
5. Use **End voice conversation** when you are done asking questions. The browser keeps listening during pauses and after doctor information replies. A provisional slot expires after three minutes. If it expires before you confirm, the agent offers available dates again.

If **Listening…** stays on screen while you speak, check browser microphone permission and the selected input device. Use headphones to reduce echo. If the app detects speech and the transcript is wrong, try a short Bangla phrase or type the next turn. If the microphone button says voice is disabled, check that the old server stopped and the new one started with `BROWSER_VOICE=1`.

`curl http://127.0.0.1:8000/voice/status` should show `"doctor_selection":"ollama"` and `"model_available":true`. The voice panel also reports when the configured daemon cannot see the model. A timeout or invalid choice returns to the regular clarification prompt. Use `INTENT_BACKEND=rules` to run this setup without Ollama.

Chrome completed one synthetic booking with a spoken opening request, typed details and button confirmation. Mixed Bangla-English requests, names and phone digits remain unreliable in the benchmark. This setup runs on loopback using local models. The demo saves the transcript in SQLite and keeps microphone audio in memory during the call. [Benchmark results](docs/voice-benchmark.md#browser-recognition-comparison-on-linux)

On a fresh checkout, install the optional voice dependencies and provision the two models before using the command. Keep the Piper `.onnx.json` sidecar next to its `.onnx` file. If Piper is installed in the activated Python environment, omit `PYTHONPATH`. Omitting `BROWSER_PIPER_MODEL` selects the eSpeak NG fallback when installed. [Piper runtime](https://pypi.org/project/piper-tts/1.8.0/) · [Bengali Piper voice](https://huggingface.co/rhasspy/piper-voices/tree/e9ab671/bn/bn_BD/google/medium) · [Bengali-tuned Whisper model](https://huggingface.co/SayedShaun/bengali-whisper-medium-ct2)

### Audio uploads and benchmarks

The upload profile below uses `requirements-voice.txt`, a local Whisper snapshot and eSpeak NG. Optional IndicConformer benchmarking also needs `onnx-asr` and its own local model. Use synthetic recordings. Provision dependencies and model snapshots only when authorized. [Voice benchmark setup and model provenance](docs/voice-benchmark.md)

In the activated Python environment, when installing the optional Python dependencies is authorized, use:

```bash
python -m pip install -r requirements-voice.txt
# Only for the optional IndicConformer benchmark:
python -m pip install onnx-asr
```

Once they are already available, generate the eSpeak synthetic fixtures and compare the same four cases on CPU and GPU:

```bash
python -m scripts.voice_fixtures
WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 python -m scripts.evaluate_voice --stage stt --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-linux-cpu.json
WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16 python -m scripts.evaluate_voice --stage stt --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-linux-cuda.json
```

GPU tests may require additional compatible CUDA libraries; diagnose preflight errors rather than assuming CUDA was used. The evaluator samples device-wide VRAM and includes subprocess/model startup in its latency; the samples may include other processes. Compare error rates and exact critical fields, not just speed. One eSpeak voice is insufficient to establish caller accuracy. IndicConformer remains benchmark-only:

```bash
python -m scripts.evaluate_voice --stage stt --indicconformer-dir .local/models/bengali-indicconformer --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-linux-indicconformer.json
```

For the browser audio-upload demo, with local Whisper, Python voice dependencies and eSpeak already installed:

```bash
DATABASE_URL=sqlite:///./.local/demo.db STT_BACKEND=whisper TTS_BACKEND=espeak INTENT_BACKEND=rules WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For CUDA, substitute `WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16` only after verifying it. Upload fabricated audio through the local page; audio is limited to 30 seconds and 2 MB in the browser. Final affirmative booking confirmation must be typed. This is file upload, not live microphone or SIP calling. Earlier Mac tests missed the booking phrase; speech feasibility remains conditional.

The optional Ollama classifier requires an already provisioned local Qwen3 model and cloud-disabled, loopback-only daemon. Keep `INTENT_BACKEND=rules` as the default until measured evidence supports a change. See [voice-benchmark.md](docs/voice-benchmark.md) for commands and prior results.

## 5. Optional PostgreSQL test

With Docker and the PostgreSQL image already available, use the disposable Compose database:

```bash
docker compose -p hospital-phase00 config -q
docker compose -p hospital-phase00 up -d --wait --pull never db
TEST_POSTGRES_URL='postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital' python -m pytest -q --postgres
docker compose -p hospital-phase00 down
```

The test database role needs permission to create and drop test schemas. Compose `down` retains the named volume. SQLite results do not establish PostgreSQL concurrency correctness. An image download or system installation requires separate authorization for the agent.

## 6. Secured PostgreSQL and Keycloak

Use the [Phase 02 local guide](docs/PHASE_02_LOCAL.md) to apply migrations, seed the two tenants and test browser login. The secured API uses a different entry point from the SQLite simulator.

## 7. Continue with Codex

Use the copyable **Phase 01 Linux/NVIDIA follow-up** in [CODEX_PROMPTS.md](CODEX_PROMPTS.md), review its evidence and then explicitly choose the next phase. Phase 01 remains conditional until the outstanding recognition and listening gates are assessed; selecting Phase 02 does not automatically close them. Review each phase and approve the next separately. Paid services, public SIP, real SMS, real patient data and hospital deployment remain out of scope until explicitly authorized after local success.
