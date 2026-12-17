# Improvements for the Bangla Hospital Voice Agent

Start by measuring how accurately people can complete a browser booking by speaking and how long they wait for each reply. Use that baseline to improve Whisper, reduce avoidable waits, and test whether broader Qwen use helps. The current [pipeline walkthrough](pipeline.md) explains the implementation these proposals build on.

## What the current evidence shows

- The recorded browser run used real local Whisper, Qwen3 and Piper. It completed one booking with a synthetic spoken opening, typed patient details and a confirmation button. This demonstrates that the components work together and leaves recognition through an entire voice booking unverified. [Build log](docs/BUILD_LOG.md#phase-04-follow-up--real-local-qwen3-verification)
- In the recorded comparison with two synthesized Bangla voices, Bengali-tuned Whisper Medium with text-only decoding recognized **2 of 4 booking requests** and **2 of 8 critical fields**. Both correctly recognized fields were dates. These small samples identify failure cases to investigate. [Browser recognition benchmark](docs/voice-benchmark.md#browser-recognition-comparison-on-linux)
- Whisper currently starts a subprocess and loads its model for each utterance. Browser playback starts after synthesis of the complete reply. The recorded **19.75-second** read-back measures how long the speech played. Time from the caller finishing to the first audible reply needs its own measurement. [Whisper worker](app/providers/whisper_worker.py) · [Voice session](app/voice/session.py) · [Build log](docs/BUILD_LOG.md#phase-04-follow-up--real-local-qwen3-verification)

## 1. Establish a repeatable browser baseline

Record a small local corpus with several consenting Bangla speakers reading fictional scenarios. Include different accents, Bangla mixed with English, names, dates, ages, low volume, silence, background noise, pauses within sentences and interruptions. Keep the current synthetic clips for repeatable regression checks and set aside some human recordings for final comparison. Use the same clips and expected outcomes for every candidate. Exercise the actual browser path and retain model versions and settings with the results.

| Measure | What to record |
|---|---|
| Recognition | Exact doctor, date, patient name and age after normalization. Track dropped turns and wrong-script output. |
| Conversation | Correct next action, wrong selections, clarification count, and how often the caller uses typed fallback. |
| Booking | Completion with all intake turns spoken and the explicit confirmation button used. Report this separately from completion with typed assistance. Check the saved doctor, date and name against the expected details. |
| Latency | Time from the last voiced sample to reply playback beginning in the browser. Report cold and warm p50 and p90, along with time spent waiting for turn detection, STT, dialogue, TTS and playback separately. |
| Failure behavior | Report false confirmations, duplicate bookings or mock SMS entries, and failed safety routes by scenario, including the number of cases run. |

Keep audio and transcripts in the local evaluation workflow. Use timings, model settings, outcome codes and counts in operational logs. Compare results with the SRS targets of **1.5 seconds p90** to start replying, **90%** pilot booking completion without escalation, and **99%** correct serial details in confirmed bookings. Report sample counts and keep microphone, synthetic and phone results separate. [SRS, section 5](docs/SRS.pdf) · [Prototype validation plan](codex/phases/07-prototype-validation.md)

## 2. Improve recognition and response time

- **Keep Whisper loaded between turns.** Compare a bounded, warm local worker with the current subprocess path on the same recordings. Preserve deadlines, isolate calls, discard results for superseded turns, and restart the worker if native inference gets stuck. Measure cold start, warm latency and peak memory. Compare CPU and GPU only on a host where both are working. [Speech adapter](app/voice/providers.py) · [Voice session](app/voice/session.py)
- **Tune speech detection with real microphone samples.** Start with the browser’s 600 ms silence threshold. Try a different threshold or a lightweight voice activity detector and compare premature turn endings, missed short answers and noise triggers. Include slow speakers and callers saying one-word answers or pausing within a name. [Browser voice setup](app/voice/browser.py) · [Speech detector](app/voice/media.py)
- **Make replies shorter and easier to correct.** Ask one question at a time. Show the current selection and allow callers to correct a doctor, date or age before confirming. Revalidate and replay the updated booking summary after a correction. Compare shorter Piper prompts with native Bangla listener feedback, especially for names, dates and numbers. Try sentence-by-sentence playback only if the timing breakdown shows synthesis is a meaningful source of delay. Keep the confirmation button tied to completion of the full read-back. [Dialogue](app/dialogue.py) · [Browser playback](app/static/voice-ui.js)

**Acceptance check.** On the same held-out recordings, show which changes improve exact field accuracy, reduce retries or shorten time to first playback. Check that interruptions still clear the old reply and that shorter prompts preserve every confirmation detail.

## 3. Compare broader Qwen use with the current fallback

Test three configurations on the same transcripts and audio cases. Use time to first reply, correct next action, wrong doctor or date selections, and clarification rate to decide where Qwen earns its extra inference time.

| Configuration | What it tests |
|---|---|
| Rules only | How far deterministic matching and validation can go. |
| Current Qwen fallback | Whether Qwen helps with unclear opening intent and doctor selection. |
| Qwen on each dialogue turn in an evaluation run | Whether added interpretation helps with natural date phrases, corrections and multi-part requests. Record its suggested action alongside the app’s action so model mistakes can be reviewed without affecting the booking. |

Give Qwen the current dialogue step and only the options needed for that step. Require a typed suggestion such as a menu choice or `unclear`. If a caller says `প্রথমটা নয়, দ্বিতীয়টা`, score whether the system selects correctly or asks for clarification. Include conflicting names and numbers, prompt-like instructions in transcripts, and cases where Whisper heard the wrong words. An in-range model answer can still be wrong. Keep exact field validation, tenant selection, state changes and confirmation in application code. [Ollama adapter](app/providers/local.py) · [Voice dialogue](app/voice/domain.py) · [Doctor matching](app/doctor_selection.py)

**Acceptance check.** Enable broader interpretation only on steps where the comparison shows better decisions without more wrong selections or missed safety routes. Keep a fast rules path for clear input and a clarification prompt for uncertainty.

## 4. Close booking and staff review gaps

- **Recover capacity from abandoned holds.** Today the allocator increments `next_serial` when it creates a hold. Agree on when a provisional serial can be reused and reclaim the corresponding capacity inside a transaction. Preserve committed serials and add idempotency for repeated confirmation, retries and reconnects. Exercise the Phase 03 last-slot race with 20 contenders on PostgreSQL, plus simultaneous expiry and confirmation, cancellation and transaction rollback. [Booking service](app/booking.py) · [Phase 03 acceptance gate](codex/phases/03-booking-engine.md)
- **Make fallback useful.** Offer typing when recognition fails and show whether a booking was saved when audio or the connection fails. Add coverage for genuine emergency phrases, negation, requests for a human, complaints, unclear medical questions and out-of-scope requests. Have the application use verified referral wording and keep the demo staff response explicit about review. Give staff a clear escalation reason and track who handles it in the secured profile. [Current safety rules](app/intent.py) · [Prototype scope](docs/PROTOTYPE_SCOPE.md)
- **Exercise SMS delivery locally.** Extend the current `SIMULATED` row with a local outbox and fake delivery outcomes. Check that confirming a booking enqueues once and that retries and duplicate status updates preserve the same message record. Use fabricated numbers in delivery fixtures. [Phase 03 acceptance gate](codex/phases/03-booking-engine.md)

## 5. Validate the rest of the system locally

Once the browser and booking changes have evidence, validate staff sign-in and tenant-scoped access to calls, bookings and recordings against the secured PostgreSQL profile. Exercise a small staff flow from reviewing an escalation through marking it handled. Then run two local softphone calls through Asterisk to check 8 kHz recognition, keypad confirmation, interruption, recording scope and staff fallback when the voice worker stops. Run an isolated backup and restore exercise with synthetic data. Keep the demo local and use simulated SMS throughout. [Secured API guide](docs/PHASE_02_LOCAL.md) · [Voice lab guide](docs/PHASE_04_LOCAL.md) · [Local integration gate](codex/phases/06-local-integration.md)
