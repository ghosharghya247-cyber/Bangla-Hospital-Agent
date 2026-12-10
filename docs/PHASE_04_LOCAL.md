# Phase 04 local voice lab

Phase 04 has a working synthetic AudioSocket harness and an opt-in Asterisk configuration. The actual Bangla booking and two-softphone SIP gates remain open. Use only fabricated names and numbers. Keep this profile off public networks and trunks.

## Run the synthetic checks

From the repository root in the provisioned Python environment:

```bash
conda activate hospital-agent
python -m pytest -q
python -m scripts.verify_phase00
python -m scripts.voice_lab
```

The harness binds an ephemeral localhost port. It uses a temporary SQLite database and a synthetic AudioSocket caller with provider doubles. It checks the greeting, final versus partial recognition, doctor and date selection, keypad and spoken input, explicit confirmation, simulated SMS, timestamped turns, and stereo recording. It prints one JSON report and removes the disposable data on exit.

To repeat the harness with the PostgreSQL runtime role, create an empty database named `hospital_phase04_lab` on a disposable local PostgreSQL server with the roles from `infra/postgres/01-roles.sql`. For example, using a freshly started Phase 02 database service:

```bash
docker compose -p hospital-phase04 up -d --wait --pull never db
docker compose -p hospital-phase04 exec -T db psql -U demo -d postgres -v ON_ERROR_STOP=1 -c 'CREATE DATABASE hospital_phase04_lab'
MIGRATION_DATABASE_URL=postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital_phase04_lab python -m alembic upgrade head
PHASE04_LAB_RUNTIME_URL=postgresql+psycopg://bha_api:local_phase02_only@127.0.0.1:5433/hospital_phase04_lab python -m scripts.voice_lab --postgres
docker compose -p hospital-phase04 down
```

Use a fresh lab project or database for a repeat. The harness seeds its two tenants, then expects a single new call and an empty booking list before confirmation. The stopped Compose project retains its volume.

To measure one actual provider call, supply an already available synthetic 8 kHz or 16 kHz mono PCM16 WAV:

```bash
WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8 python -m scripts.voice_lab --clip .local/voice-fixtures/phone-noise/booking.wav
```

This probe intentionally stops after the first recognized turn. Exit 2 means the clip did not enter booking. It records first-frame timing after the last voiced frame, including endpointing and provider costs. It is a socket measurement before the SIP or speaker path. Whisper starts a fresh cancellable subprocess for each utterance and currently emits only a final recognition result. eSpeak synthesis is also cancellable. The energy detector is a narrowband lab baseline and has no echo cancellation. The rule intent classifier remains the default. Optional local Ollama classification requires verified local, cloud-disabled operation and a provisioned model. Neither a transcript nor an intent result can commit a voice booking.

## Configure two local softphones

Use an already approved local Asterisk installation. The templates target Asterisk 22 with the AudioSocket dialplan application and DTMF support. Check the installed build before copying configuration.

```bash
asterisk -V
asterisk -rx 'core show application AudioSocket'
asterisk -rx 'module show like audiosocket'
asterisk -rx 'core show function UUID'
asterisk -rx 'core show function STAT'
command -v linphone
command -v sipp
```

Follow the [AudioSocket application reference](https://docs.asterisk.org/Asterisk_22_Documentation/API_Documentation/Dialplan_Applications/AudioSocket/) and [protocol reference](https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/). AudioSocket supplies bidirectional 8 kHz PCM and DTMF after Asterisk has negotiated and decoded G.711. This lab path uses AudioSocket directly and does not need an exposed ARI endpoint.

Review `infra/asterisk/extensions.conf` and `infra/asterisk/pjsip.conf` against the **local lab** running config. Replace both SIP password placeholders with different secrets, set the dialplan's `BHA_DONE_DIR` to the absolute completion directory below, allow the Asterisk service account to read that directory, and reload via the operator's approved process. Keep the recording directory private to the API and worker. The templates bind SIP and media to loopback. With two devices on an approved isolated LAN, bind SIP to the PBX's private LAN address and restrict endpoint ACLs to the two test devices. Keep the Python media socket loopback-only. Do not forward SIP ports or use public numbers.

Keep the Phase 02 PostgreSQL database migrated and seeded, including `line-demo-a`. Run the worker with the non-owner login and the actual local speech providers. The tenant and line are fixed by the operator at startup for that localhost port, so neither a caller ID nor a transcript can select a tenant.

```bash
export DATABASE_URL=postgresql+psycopg://bha_api:local_phase02_only@127.0.0.1:5433/hospital
export PRIVATE_RECORDINGS_DIR="$PWD/.local/recordings"
export BHA_COMPLETION_DIR="$PWD/.local/voice-completed"
export STT_BACKEND=whisper TTS_BACKEND=espeak INTENT_BACKEND=rules
export WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8
python -m app.voice --tenant demo-a --line line-demo-a --port 9019 --max-calls 1
```

- Register the two Linphone profiles as `lab-caller` and `lab-staff`. First call `701` and verify the staff profile rings without the worker.
- Call `700` and wait for the Bangla AI and recording disclosure. The worker begins taking caller audio after the disclosure plays. Try silence, an administrative question, a fabricated booking and interrupting an agent reply. Use keypad numbers to select a doctor or date. For age or phone, enter digits followed by `#`. Press `*` to route to the local staff extension.
- Press `1` only after hearing the full booking read-back to confirm or `2` to cancel. An early key replays the read-back. A spoken yes alone cannot commit. Disconnect before confirmation and verify that the hold is marked cancelled with no booking or simulated SMS. Released holds still consume provisional capacity under the existing allocation policy.
- With a synthetic staff access token from the Phase 02 guide, inspect `GET /api/calls/{id}`, list assets at `GET /api/calls/{id}/recordings`, then fetch the authorized asset. Check transcript timestamps, the call summary and both channels. A different tenant should receive a 404.
- Stop the worker and dial `700` again. The PBX should route to `701` without inference. Repeat with a local provider error and with the process stopping mid-call. The dialplan checks a private per-call completion marker after AudioSocket returns, so a successful TCP close alone cannot suppress fallback. These PBX checks are still unverified.
- Run two simultaneous calls and a local SIPp load/interruption test after installing and verifying the lab tools. Start with two calls and document audio latency, reconnect behavior, process memory and any queueing. The configured admission limit is a resource guard and does not establish the SRS capacity.

Live Keycloak browser acceptance and the unimplemented Phase 03 capacity-reclaim, retry/outbox and identity details remain separate prerequisites for expanding the lab. Clinical routing remains based on the existing limited rules and has no real-world validation. The demo cannot promise an actual callback.
