# Phase 01 — Free local AI and audio feasibility

**SRS references:** FR-1.3, FR-1.4, FR-1.8; §4.3–4.4; NFR-1,4,9,11,12

## Instructions

Isolate local provider adapters and add typed configurations, timeouts, optional dependency checks and synthetic fixtures. Benchmark multilingual faster-whisper small on CPU then CUDA if available, Qwen3 4B via local Ollama then 8B only if resources permit, and eSpeak NG Bengali. Implement Bangla digit/number/date normalization and conservative confirmation recognition (negated or mixed phrases must not confirm). Add reproducible evaluation script with consent-free synthetic WAV fixtures, code switching, doctor names, accents as available, noisy 8 kHz phone audio, silence and emergency/out-of-domain cases. Evaluate exact entity accuracy, WER/CER, classification, p50/p90 latency and peak VRAM; TTS intelligibility/naturalness requires human assessment. Keep no-API mock default. Record model/weight licenses and hardware. Do not install OS packages or download large models without permission; give commands if unavailable.

## Acceptance gate

Offline unit tests pass; audio upload works on enabled local setup; no external AI traffic; publish measured metrics and unmeasured gaps separately. At least test Bengali digits, explicit yes/no, uncertainty and timeout paths. 1.5 s p90 and 90%/99% SRS targets are later gates, not assumed. If model or GPU unavailable, report blocker rather than fabricate output.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
