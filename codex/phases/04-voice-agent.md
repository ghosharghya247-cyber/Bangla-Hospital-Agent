# Phase 04 — Real-time Bangla voice and local SIP

**SRS references:** FR-1.1–1.10, FR-2.1–2.9, FR-3.1–3.6; §4.2,4.4; NFR-1–4,8,11

## Instructions

Review Phase 01 speech evidence and prior booking/security gates first. Select local adapters based on measured critical-field accuracy, intelligibility and licenses; IndicConformer remains benchmark-only until separately integrated and tested. Verify NVIDIA/CUDA on the actual host and measure combined memory, latency and worker recovery. The 12 GB GPU is not evidence of SRS concurrency. Keep the voice gate open if prerequisites are unmet.

Implement async per-call session orchestration, bounded audio buffers, G.711/PCM16 conversion, VAD/endpointer, partial vs final STT, cancellation-safe playback, barge-in, timeouts and state transitions. Use local Whisper/Ollama/eSpeak adapters; fixed grounded response rendering, allowlisted tools and strict schemas. No booking based on interim STT or model inference. Handle Bangla-English, normalized names/digits, unknown info, medical advice/emergency, complaints and staff request; two retries then escalate. Integrate Asterisk LAN SIP extensions + Linphone using a version-supported ARI/media bridge (verify actual installed Asterisk capability; no public trunk). Include a dialplan fallback to test staff extension independent of AI, DTMF, hangup and dual-channel recording with disclosure, private storage and per-call timestamped transcript/summary. Log call outcomes on disconnect; release holds. Add synthetic call harness and tests for interruption, silence, drop, overlapping calls and provider failure. No promise of actual staff callback.

## Acceptance gate

Two local softphones can call the test extension with no paid service; booking and mock SMS succeed; audio playback can be interrupted; both caller and agent audio/transcript linked; failure forwards to test staff; no fabricated answer or duplicate booking after cancellation. Run synthetic and SIPp tests where installed; measure latency and resource use, record missing packages/config. Local capacity is measured not assumed. If SIP unavailable, keep a documented audio harness, mark SIP gate incomplete.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
