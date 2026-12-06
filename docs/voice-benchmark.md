# Phase 01 local voice benchmark

**Gate status — conditional.** Local CPU ASR, Qwen3 4B and eSpeak NG ran on the M4 after provisioning. The enabled upload returned a valid reply WAV, but the booking fixture did not reach doctor selection. The benchmark used synthetic text and audio.

## Measured here

The host was an arm64 MacBook Air with an Apple M4 (10 CPU cores, 8 GPU cores), 16 GB unified memory, macOS 27.2.1 and Python 3.12.16. There was no NVIDIA CUDA device or `nvidia-smi`. No discrete peak VRAM was measured.

| Check | Observation |
|---|---|
| Offline suite | 42 passed in the voice environment. The base environment returned 41 passed and one skip for the optional decoder dependency. Both had the existing Starlette/AnyIO deprecation warning. |
| Speech-independent rule classifier | 15/16 labeled text cases (93.75%). 100 repetitions gave 1500/1600 correct with p50 **0.00425 ms** and p90 **0.00687 ms** on 1600 calls. The same mixed phrase `হ্যাঁ কিন্তু বুক করবেন না` was labeled booking intent at the initial intent stage each time. At the confirmation stage mixed and negated phrases are uncertain, and an audio transcript alone never commits a booking. |
| Audio fixtures | Generated all 34 WAVs with eSpeak NG 1.52.0 and reproduced the bundled silence and phone-noise controls byte for byte. |
| Whisper small CPU/int8, clean 16 kHz | 17/17 calls returned. WER 245.8%, CER 205.1%, exact entities 0/6, confirmation labels 2/4 with zero false affirmatives. No false positive on the silence control. Cold p50 25.13 s and p90 30.10 s. |
| Whisper small CPU/int8, noisy 8 kHz | 17/17 calls returned. WER 128.8%, CER 141.8%, exact entities 0/6, confirmation labels 2/4 with zero false affirmatives. No false positive on the noise-only control. Cold p50 35.29 s and p90 40.07 s. |
| Whisper large-v3-turbo CPU/int8 | One run against the same clean eSpeak booking clip used for Small. Expected `সিরিয়াল বুক করতে চাই` and received `ইরিগ করো করাাা.`. WER 100%, CER 72.2%, exact text 0/1. The single cold call took 11.86 s. |
| eSpeak NG WAV synthesis | Eight prompts generated successfully. p50 11.05 ms and p90 12.06 ms for the complete WAV. The operator ran `afplay`. No formal intelligibility or naturalness score was supplied. |
| Local Qwen3 4B | Ollama 0.40.21, Q4_K_M, 11/16 correct, p50 527.71 ms and p90 752.33 ms. Missed the info, patient name, clinical, complaint and out-of-domain fixtures in raw classification. The application applies its separate deterministic safety checks first. `ollama ps` reported 3.2 GB, 100% GPU and context 4096. This is the loaded model report on unified memory. |
| Enabled upload | HTTP 200, valid PCM16 reply, dialogue stayed at `intent`. Whisper returned `शिदिए बुख़ोड़ेटा` for `সিরিয়াল বুক করতে চাই`. The semantic check exited 2. |
| SQLite demo regression | Seven text turns passed through ASGI with one synthetic booking and one simulated SMS after typed confirmation. The offered date and read-back used DD/MM/YYYY. |

The rule timings measure an in-process text function. The three emergency, clinical and complaint fixture hits establish only keyword behavior. The ASR errors can exceed 100% because insertions contribute to the edit count. CPU measurements include subprocess startup and model loading and use one synthesized voice. They establish a poor result for this voice/model pairing. The corpus is small, and repeated cases measure timing rather than expanding the accuracy sample.

## Remaining evidence

| Candidate or gate | Blocker and remaining evidence |
|---|---|
| Speech quality and upload | Repeat the booking upload with an independently synthesized, intelligible Bengali voice and compare transcripts. Human listening scores, accent coverage, browser playback, streaming, barge-in and real phone audio are unverified. The 1.5 s p90, 90% pilot completion and 99% booking-detail accuracy in the SRS remain later gates. |
| CUDA and VRAM | CUDA and peak NVIDIA VRAM require compatible NVIDIA hardware. |
| Qwen3 8B | Deferred. The current rules scored 15/16 on this text corpus, ahead of Qwen3 4B's 11/16. Keep rules as the default. |

## Provenance and runtime candidates

| Component | License and version evidence |
|---|---|
| faster-whisper and Whisper small weights | MIT upstream code and MIT Systran CTranslate2 conversion of multilingual Whisper small. Benchmarked faster-whisper 1.2.1, CTranslate2 4.9.2 and PyAV 19.0.2. Snapshot `536b0662742c02347bc0e980a01041f333bce120`, weight SHA-256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`. [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [Systran small snapshot](https://huggingface.co/Systran/faster-whisper-small) |
| Ollama and Qwen3 | MIT Ollama runtime. Apache-2.0 upstream 4B and 8B weights. The evaluator records the daemon version, local tag, digest and quantization/details when exposed by the local inventory. Verify the exact distribution files if adopting any packaged build. [Ollama license](https://github.com/ollama/ollama/blob/main/LICENSE) · [Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B) · [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B) |
| eSpeak NG Bengali `bn` | GPL-3.0-or-later for the engine, with separate notices for some components. The Bengali voice is a formant synthesizer. The evaluator records the installed release and exports listening samples when the binary is present. No engine or weights are bundled. [eSpeak NG license and synthesis notes](https://github.com/espeak-ng/espeak-ng#license-information) |
| Fixtures | In-repo authored Bangla text and digitally generated controls contain no recorded speakers or patient data. The optional generator applies eSpeak Bengali to the text, then writes clean 16 kHz and simulated noisy 8 kHz versions. One synthesized voice provides functional coverage. Regional accent evidence remains open. |

## Reproduce on a local host

Use Python 3.12 and the dev requirements. If dependencies, OS tools or weights are absent, provisioning is a separate step requiring authorization before this agent performs it. Example commands for an authorized setup follow. Use any already available local snapshot in preference to downloading again.

```bash
# Optional OS/Python setup and downloads after approval
# Ubuntu: sudo apt install espeak-ng
# macOS with Homebrew: brew install espeak-ng
python -m pip install -r requirements-dev.txt -r requirements-voice.txt
hf download Systran/faster-whisper-small --local-dir .local/models/faster-whisper-small
# After Ollama is installed, start it in its own terminal:
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
# In another terminal, only after authorizing model acquisition:
ollama pull qwen3:4b
```

Verify that the daemon logs `Ollama cloud disabled: true`. The application only connects to literal loopback origins, ignores HTTP proxy environment variables and checks that the chosen tag is present in the local model inventory before sending classification text. Whisper takes a local snapshot path and runs with Hugging Face offline mode and telemetry disabled. [Ollama local-only setup](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

If `hf download` prints a cache snapshot path, set `WHISPER_MODEL_DIR` to that printed path or link it at `.local/models/faster-whisper-small`. The M4 workspace uses the existing cache through that link. Keep the download command on one shell line when using `--local-dir`.

```bash
export STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules
python -m pytest -q
python -m scripts.verify_phase00
python -m scripts.voice_fixtures --controls-only --out .local/voice-controls
python -m scripts.evaluate_voice --stage rules --repeat 100 --out .local/phase01-rules.json

# With eSpeak installed, create the speech WAVs and score CPU ASR first.
espeak-ng --version
python -m scripts.voice_fixtures
WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 \
  python -m scripts.evaluate_voice --stage stt --out .local/phase01-cpu.json

# Only on a compatible NVIDIA machine with the CUDA runtime already available.
nvidia-smi
WHISPER_MODEL_DIR=.local/models/faster-whisper-small WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16 \
  python -m scripts.evaluate_voice --stage stt --out .local/phase01-cuda.json

OLLAMA_MODEL=qwen3:4b python -m scripts.evaluate_voice --stage ollama --out .local/phase01-qwen4b.json
# Optional after 4B resource review, with 8B already provisioned.
OLLAMA_MODEL=qwen3:8b python -m scripts.evaluate_voice --stage ollama --out .local/phase01-qwen8b.json
python -m scripts.evaluate_voice --stage tts --out .local/phase01-espeak.json
python -m scripts.evaluate_voice --stage upload --out .local/phase01-upload.json
```

By default the evaluator repeats each selected provider case three times. It reports latency percentiles for successful calls and separates missing fixtures and failed requests. STT timings include subprocess startup, model load and full transcription for each WAV. This design enforces a deadline on native inference. Ollama timings include the local inventory check and response, with an HTTP timeout and bounded generation. eSpeak timings end after the complete WAV is generated. On NVIDIA hardware, device-wide VRAM is sampled every 100 ms and includes other processes. Run on an otherwise idle GPU and report the baseline and observed peak. Empty transcripts on the silence and noise controls are scored separately from WER/CER. The clip-level exact entity score covers six fields across separate prompts, and confirmation results include false affirmatives. A blocked or incomplete selected stage exits 2.

### Manual acceptance

- [x] Run the default suite and synthetic text demo with no AI running.
- [x] Regenerate clean silence and noisy 8 kHz controls. Exercise upload and failure handling with test doubles.
- [x] Generate all 34 WAVs and measure CPU Whisper, eSpeak and Qwen3 4B on the M4.
- [ ] On suitable NVIDIA hardware, run CUDA separately and record VRAM. Qwen3 8B remains deferred.
- [ ] Close the enabled booking upload gate with independently synthesized speech. The existing HTTP check returned a valid WAV but missed the booking intent. Verify the browser path with synthetic data and typed final confirmation.
- [ ] Have native Bangla listeners assess pronunciation of names, dates, serials, phone digits and fees, with blind intelligibility and naturalness ratings. Report accent coverage and limits. Keep the SRS performance targets separate from these clip checks.
- [ ] Review the Phase 01 evidence and close the remaining upload and measurement gaps before approving the next phase.

## Compare one recording

The local evaluator can run the exact same WAV or M4A through two installed snapshots without opening the browser, creating a call, or sending audio over the network. Use only a synthetic test clip with fabricated content. The report prints the transcript and, when a reference is provided, normalized word/character error and exact-text match.

```bash
python -m scripts.evaluate_voice --stage stt --clip /path/to/test.m4a --reference 'সিরিয়াল বুক করতে চাই' --repeat 1
```

For a larger candidate, use the MIT-licensed CTranslate2 conversion of multilingual Whisper large-v3-turbo. The operator installed it from the Mac's Terminal after the managed session could not resolve Hugging Face. The single-clip comparison above still missed the booking phrase. [Pinned snapshot and license](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/tree/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf)

```bash
hf download dropbox-dash/faster-whisper-large-v3-turbo --revision 0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf --local-dir .local/models/faster-whisper-large-v3-turbo config.json model.bin preprocessor_config.json tokenizer.json vocabulary.json
WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_TIMEOUT_S=120 python -m scripts.evaluate_voice --stage stt --clip /path/to/test.m4a --reference 'সিরিয়াল বুক করতে চাই' --repeat 1
```

The proposed next comparison is the Bengali-specific AI4Bharat IndicConformer ONNX export. The MIT-labeled int8 model file is 138 MB. Benchmark it offline on the same short synthetic clips with multiple Bengali voices, including fabricated names, dates, digits and noisy audio. Compare exact field matches and latency before integrating the candidate into the app. [AI4Bharat model card](https://huggingface.co/ai4bharat/indicconformer_stt_bn_hybrid_ctc_rnnt_large) · [Pinned ONNX export](https://huggingface.co/OpenVoiceOS/ai4bharat-indicconformer-bn-onnx/tree/46053d8f1c1b1ed12eb1b34f3f7ccf8512fb08b1)

From the project folder in the Mac's Terminal, install the optional benchmark dependency and download only the approved int8 snapshot:

```bash
conda activate hospital-agent
python -m pip install onnx-asr
hf download OpenVoiceOS/ai4bharat-indicconformer-bn-onnx --revision 46053d8f1c1b1ed12eb1b34f3f7ccf8512fb08b1 --local-dir .local/models/bengali-indicconformer config.json model.int8.onnx vocab.txt
```

The first comparison uses the booking phrase, doctor name, date and phone number in both the clean and noisy 8 kHz profiles. Both engines start a fresh local worker for each clip. The reports record the same fixture hashes and the respective model hashes.

| First comparison | Exact critical fields | WER | Cold p50 / p90 |
|---|---:|---:|---:|
| Turbo on four clean clips | 0/3 | 126.1% | 14.71 s / 23.72 s |
| Turbo on four noisy 8 kHz clips | 0/3 | 134.8% | 19.74 s / 23.86 s |
| IndicConformer on four clean clips | 0/3 | 47.8% | 0.51 s / 0.52 s |
| IndicConformer on four noisy 8 kHz clips | 0/3 | 56.5% | 0.53 s / 0.55 s |

Both engines returned results for the same eight clips with zero provider failures and zero exact transcript matches. IndicConformer reduced word errors and cold latency. It still missed the booking phrase and all three critical fields in each profile. One synthesized voice and four clips per profile give a feasibility signal. Native-speaker and booking-path evidence remain open.

```bash
WHISPER_MODEL_DIR=.local/models/faster-whisper-large-v3-turbo WHISPER_TIMEOUT_S=120 WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 python -m scripts.evaluate_voice --stage stt --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-turbo-comparison.json
python -m scripts.evaluate_voice --stage stt --indicconformer-dir .local/models/bengali-indicconformer --case booking --case doctor-name --case date --case phone --repeat 1 --out .local/phase01-indicconformer-comparison.json
```

For a single synthetic M4A or WAV, replace the four `--case` selections with `--clip /path/to/test.m4a --reference 'expected Bangla text'`. The IndicConformer path is available only in the benchmark.
