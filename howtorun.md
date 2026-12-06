# Run the Bangla hospital agent on a Mac

Use your Mac's Terminal and the existing Python 3.12 environment. All demo data should be fabricated. The browser connects to the local machine only.

```bash
cd "$HOME/Downloads/bangla_hospital_agent"
conda activate hospital-agent
```

If this is a fresh checkout without the environment, create it and install the development dependencies first.

```bash
conda create -n hospital-agent python=3.12
conda activate hospital-agent
python -m pip install -r requirements-dev.txt
```

## Start the text demo

```bash
DATABASE_URL=sqlite:///./.local/demo.db STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Keep Terminal open and visit [the local demo](http://127.0.0.1:8000). Select `demo-a` and send these as separate text turns. The first turn starts a call automatically.

```text
সিরিয়াল বুক করতে চাই
১
১
নমুনা রোগী
২৫
01000000000
হ্যাঁ
```

The booking and simulated SMS appear after the typed confirmation. Press **Ctrl+C** to stop the server before choosing a different startup command.

If the demo has no available dates because the seed slots are old, start with a separate SQLite file. The existing file and its history stay available.

```bash
demo_dir=$(mktemp -d)
DATABASE_URL="sqlite:///$demo_dir/demo.db" STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Turn on browser audio uploads

Run **one** of these commands from the activated environment. They use the Whisper snapshots already installed in this workspace, enable eSpeak replies, and keep the rule classifier.

**Whisper Small**

```bash
DATABASE_URL=sqlite:///./.local/demo.db WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 STT_BACKEND=whisper TTS_BACKEND=espeak INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Whisper Large v3 Turbo**

```bash
DATABASE_URL=sqlite:///./.local/demo.db WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 WHISPER_TIMEOUT_S=120 STT_BACKEND=whisper TTS_BACKEND=espeak INTENT_BACKEND=rules python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Refresh the local demo, choose a test recording, and click **Send audio**. M4A (including Voice Memos exports), MP3, WAV, FLAC, Ogg/Opus, and other common formats are supported. The browser allows up to 30 seconds and 2 MB per upload. Use typed confirmation for bookings. The current voice benchmarks still show recognition errors.

## Test a recording with IndicConformer

IndicConformer runs in the benchmark CLI. Keep the website closed or run the command in a separate Terminal window. Replace the file path and reference phrase with your test clip and the exact words spoken. Keep patient information out of the recording.

```bash
python -m scripts.evaluate_voice --stage stt --indicconformer-dir .local/models/bengali-indicconformer --clip "/path/to/your-recording.m4a" --reference "সিরিয়াল বুক করতে চাই" --repeat 1
```

Check `transcripts` for the recognized text, `exact_text` for the normalized match count, and `latency` for the measured time. Compare the same clip with Turbo:

```bash
WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 WHISPER_TIMEOUT_S=120 python -m scripts.evaluate_voice --stage stt --clip "/path/to/your-recording.m4a" --reference "সিরিয়াল বুক করতে চাই" --repeat 1
```

## Run the checks and benchmarks

```bash
python -m pytest -q
python -m scripts.verify_phase00
```

To reproduce the eight-clip model comparison, generate the speech fixtures with eSpeak NG, then run both engines on the same four prompts in clean and noisy audio.

```bash
python -m scripts.voice_fixtures
WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 WHISPER_TIMEOUT_S=120 python -m scripts.evaluate_voice --stage stt --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-turbo-comparison.json
python -m scripts.evaluate_voice --stage stt --indicconformer-dir .local/models/bengali-indicconformer --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-indicconformer-comparison.json
```

To check eSpeak output and listen to the generated booking prompt:

```bash
python -m scripts.evaluate_voice --stage tts --repeat 1 --out .local/phase01-espeak.json
afplay .local/voice-listening/booking.wav
```

## Optional local Ollama benchmark

Start the already installed Ollama daemon in a second Terminal window and leave it open.

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

From the project folder in the first window, benchmark the already installed Qwen3 4B model.

```bash
OLLAMA_MODEL=qwen3:4b python -m scripts.evaluate_voice --stage ollama --repeat 1 --out .local/phase01-qwen4b.json
ollama ps
```

Qwen3 4B classifies text intent. Whisper handles audio transcription in the browser demo.

## Optional local PostgreSQL test

With Docker Compose and the PostgreSQL image already available locally, start just the database. Use the disposable credentials from Compose.

```bash
docker compose -p hospital-phase00 config -q
docker compose -p hospital-phase00 up -d --wait --pull never db
TEST_POSTGRES_URL='postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital' python -m pytest -q --postgres
docker compose -p hospital-phase00 down
```

If an optional dependency or model is missing, see the installation commands and measured results in the [voice benchmark guide](docs/voice-benchmark.md). PostgreSQL setup and remaining acceptance checks are in the [build log](docs/BUILD_LOG.md).
