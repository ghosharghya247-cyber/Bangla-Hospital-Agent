# Bangla Hospital Voice Agent pipeline

The website is a local demo of a Bangla hospital reception desk. A caller can ask about configured doctors, choose an appointment, or make a request that needs staff review. The browser sends microphone audio to a Python FastAPI server. **Whisper transcribes each turn, the app decides what to do, and Piper or eSpeak NG speaks the app’s reply.** The demo uses synthetic hospital data and stores confirmed bookings in SQLite.

```mermaid
flowchart LR
    M[Browser microphone] -->|PCM audio over WebSocket| V[Speech detection and turn buffer]
    V -->|Finished utterance| W[Local Whisper]
    W -->|Final transcript| D[Dialogue rules and call state]
    D <-->|Eligible ambiguous turns| Q[Optional Qwen3 via Ollama]
    D <-->|Doctors, slots, holds and bookings| DB[(SQLite)]
    D -->|Bangla reply text| T[Piper or eSpeak NG]
    T -->|PCM audio over WebSocket| S[Browser speaker]
```

## 1. The caller opens the website and starts talking

FastAPI serves the plain HTML and JavaScript interface at `http://127.0.0.1:8000`. With `BROWSER_VOICE=1`, clicking **Start voice conversation** asks for microphone permission and opens a WebSocket at `/voice/live`. The browser and server keep this connection open across turns. Audio travels as binary messages. Status, transcript and button events travel as JSON.

The server checks that the connection originates from the same loopback website and admits one live browser conversation per server process. It creates a call ID for Demo Hospital A (`demo-a`), saves the configured greeting and plays it aloud. The caller starts sending audio when the browser shows **Listening…**. [FastAPI entry point](app/main.py) · [Browser voice endpoint](app/voice/browser.py) · [Browser controls](app/static/voice-ui.js)

## 2. The server detects a complete utterance

The browser’s `AudioWorklet` converts the microphone signal to **16 kHz mono PCM16**. Each 20 ms frame contains 320 samples, or 640 bytes. The server’s energy detector starts an utterance after three consecutive frames above the threshold, includes a short buffer from just before speech began, and waits for about **600 ms of quiet** to finish the turn. The server discards an utterance that exceeds the buffer limit.

The microphone can stay active while a reply plays. If the caller speaks over a reply, the server clears playback and invalidates work from the earlier turn. A late result from that turn is ignored. Between turns the browser waits through pauses. [Audio capture](app/static/voice-capture.js) · [Speech detection](app/voice/media.py) · [Call session](app/voice/session.py)

## 3. Whisper converts the audio into text

The voice session wraps the finished PCM buffer in a WAV and passes it in memory to a local speech worker. The worker decodes it to 16 kHz mono audio and runs `faster-whisper` with a **Bangla language hint** and the `transcribe` task. The browser run guide uses a local Bengali-tuned Whisper Medium model.

Whisper converts audio into features and predicts **text tokens**, which are pieces of written text. `faster-whisper` decodes those tokens into segment text. The worker joins the segments and returns **one final Unicode string**, such as `আমি সিরিয়াল বুক করতে চাই।` The dialogue receives that string. The microphone streams audio frames, while recognition here runs once per completed utterance.

Empty or rejected transcripts can lead to a retry. The browser filters output containing Devanagari letters or marks as a guard against wrong-script recognition. If Whisper mishears a name or number, **Type this turn** lets the caller enter it in the same session and skip STT for that turn. [Whisper worker](app/providers/whisper_worker.py) · [Voice adapters](app/voice/providers.py) · [Browser configuration](howtorun.md#browser-microphone-conversation)

## 4. The app interprets the transcript and chooses the next step

The app keeps a **dialogue state** for the call. It records what the caller is being asked for and which options have already been offered. For example, `এক` can mean doctor option 1 at the doctor step and date option 1 at the date step. At the age step it is treated as an age. The app normalizes supported Bangla digits and spoken number forms, then validates the result for the current step.

The rules first check for supported emergency, medical advice, complaint and staff request phrases. Matches can trigger a fixed referral or a review outcome. These are limited phrase checks. Unclear or invalid replies get a clarification prompt and can be flagged for staff review after repeated misses. The demo gives no diagnosis or treatment advice and promises no actual callback.

**Qwen3 is optional.** With `INTENT_BACKEND=ollama`, the app can send an unclear opening transcript to the local Ollama service for an intent label (`book`, `info`, `escalate` or `unknown`). It can also ask for a doctor choice when direct matching fails and the request is eligible. For example, after hearing a doctor list, a caller might say `আপনি দ্বিতীয় যে ডাক্তার বললেন উনার কাছে যাব`. Qwen can return `{"choice":2}`. A return value of `0` means no clear selection. The app accepts a choice only if it agrees with the offered list, the checks on the caller’s words and the current call state. A timeout or invalid result leaves the app to handle the turn with its rules.

Rules are the default. Qwen runs only on eligible turns. The app handles date, name, age and confirmation through deterministic code, retrieves hospital facts from configured data, and builds each reply from that data and Bangla templates. Qwen’s output is a typed suggestion. Database access, tenant identity and booking decisions stay in the app. [Intent and safety rules](app/intent.py) · [Voice dialogue](app/voice/domain.py) · [Ollama adapter](app/providers/local.py) · [Doctor matching](app/doctor_selection.py) · [Dialogue state machine](app/dialogue.py)

## 5. An example booking from start to finish

| Caller action | What the backend does |
|---|---|
| Says `আমি সিরিয়াল বুক করতে চাই` | Recognizes the booking intent and reads the configured doctors. If the request clearly names a configured doctor, it can go directly to dates. Asking for doctor information also gives the caller a list they can choose from. |
| Says a doctor’s name or a menu number | Resolves the selection against the hospital’s doctor list. Reads the fee and offers future sessions with capacity from the database. The SQLite demo extends the seeded schedules for the next two Dhaka dates. |
| Chooses a date, then gives `নমুনা রোগী` and `২৫` | Checks that the date refers to an offered session, validates the synthetic name and age, and creates a three-minute hold for a proposed serial. It reads back the name, age, doctor, date, arrival time, fee and proposed serial. The browser flow currently skips phone collection. |
| Reviews the read-back and taps **Confirm booking** | Accepts confirmation after playback is acknowledged, then rechecks the hold. Saying `হ্যাঁ` into the microphone cannot commit the browser booking. |
| Hears the confirmed serial and goodbye | The app saves the booking and one `SIMULATED` SMS log entry in the same database transaction before speaking the goodbye. The SMS recipient is blank in this browser flow and no message goes out. |

A hold is a provisional reservation. Booking uniqueness is enforced for each hospital, session and serial, and the demo allows one booking per call. Cancellation or disconnection cancels a pending hold. If confirmation arrives after expiry, the browser offers available dates again. The current allocator advances its serial counter when creating a hold, so cancelled or expired holds can still consume capacity. A failure playing the closing audio leaves an already committed booking saved. [Booking service](app/booking.py) · [SQLite schema and transactions](app/db.py) · [Demo scope](docs/PROTOTYPE_SCOPE.md)

## 6. Piper or eSpeak turns the reply into sound

Once the dialogue chooses a reply, the server sends its text to the browser for display and to a local **text-to-speech (TTS)** worker. With `BROWSER_PIPER_MODEL` configured, Piper uses the installed voice’s `.onnx` model and `.onnx.json` configuration to synthesize a WAV. Otherwise, the browser voice mode uses eSpeak NG with its Bangla voice. The app formats dates, times, fees and serials for spoken Bangla before synthesis.

The server converts the WAV to **16 kHz mono PCM16** and sends the complete reply audio over the WebSocket. The browser converts the samples to a Web Audio buffer and plays it through the speakers. When playback finishes, it sends an acknowledgment. The server then prompts for the next turn, enables the booking buttons after the read-back, or ends the call after the closing reply. [TTS adapters](app/voice/providers.py) · [Piper worker](app/voice/piper_worker.py) · [Bangla formatting](app/bangla.py) · [Browser playback](app/static/voice-ui.js)

## What persists and how the other modes fit

| Mode | How it fits into the project |
|---|---|
| **Browser microphone** | The path above. SQLite keeps the synthetic call outcome, transcript, holds and any confirmed booking and simulated SMS. Microphone audio is processed in memory without a browser-call recording file. The demo page shows call history, transcripts, escalation handling, bookings and the SMS log. |
| **Text simulator and audio upload** | The default offline profile can exercise the booking flow with typed turns through `/calls/{id}/turn`. The optional `/calls/{id}/audio` route takes a complete audio file, transcribes it locally and can return a reply WAV. This simulator collects a synthetic phone number and uses typed confirmation. |
| **Secured PostgreSQL API** | A separate FastAPI profile uses Alembic migrations, signed staff identities and PostgreSQL row-level security. It provides tenant-scoped configuration, calls, bookings and protected recording access. Configured hospital facts such as addresses, packages and FAQs use direct lookups in this profile. |
| **Local phone lab** | A separate AudioSocket worker exercises the same voice session and booking logic with 8 kHz PCM, keypad confirmation and private stereo recordings. The repository includes Asterisk and Linphone setup guidance for a local test line. Synthetic AudioSocket verification exists, and live SIP verification is still open. |

The [SRS](docs/SRS.pdf) describes the intended hospital service. The [prototype scope](docs/PROTOTYPE_SCOPE.md) tracks what exists today. The [build log](docs/BUILD_LOG.md) records a browser booking with real local Whisper, Qwen3 and Piper using a synthetic spoken opening, typed details and a button confirmation. A fully spoken booking on the user’s microphone, Bangla recognition across accents and noise, and live SIP still need validation. Start with the [local run guide](howtorun.md#browser-microphone-conversation) for the browser demo, the [secured API guide](docs/PHASE_02_LOCAL.md) for PostgreSQL, or the [phone lab guide](docs/PHASE_04_LOCAL.md) for AudioSocket.
