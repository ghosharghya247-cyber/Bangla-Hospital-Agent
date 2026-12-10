"""Synthetic end-to-end call on the real AudioSocket worker, without a PBX."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import resource
import struct
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.foundation import schema_v1 as s
from app.foundation.database import FoundationDatabase
from app.foundation.seed import seed
from app.providers.config import LocalSettings
from app.voice.audiosocket import BYE, DTMF, FAIL, IDENTIFIER, PCM8, Listener, packet, read_packet
from app.voice.domain import VoiceDialogue
from app.voice.media import FRAME_BYTES, SILENCE, render_pcm
from app.voice.providers import Espeak, Recognition, Whisper
from app.voice.session import CallSession

TONE = struct.pack("<160h", *([2000, -2000] * 80))
TRANSCRIPTS = ("doctor এর appointment চাই", "নমুনা রোগী", "হ্যাঁ")


class ScriptedSTT:
    def __init__(self, transcripts):
        self.transcripts = iter(transcripts)

    async def recognize(self, _pcm):
        yield Recognition("হ্যাঁ", final=False)
        yield Recognition(next(self.transcripts, ""), final=True)


class TestTone:
    async def synthesize(self, _text):
        return TONE * 3


def fixture_db(folder):
    db = FoundationDatabase(f"sqlite:///{folder / 'voice.db'}")
    s.metadata.create_all(db.engine)
    seed(db)
    return db


async def wait_for(predicate, seconds=5):
    async with asyncio.timeout(seconds):
        while not predicate():
            await asyncio.sleep(0.01)


async def call_lab(folder, clip=None, runtime_url=None):
    if runtime_url:
        db = FoundationDatabase(runtime_url)
        db.verify_runtime_role()
        seed(db)
    else:
        db = fixture_db(folder)
    domain = VoiceDialogue(db, "demo-a", "line-demo-a")
    session = None
    terminal = None
    settings = LocalSettings.from_env()

    def factory(cid, peer):
        nonlocal session
        stt, tts = (Whisper(settings), Espeak(settings)) if clip else (ScriptedSTT(TRANSCRIPTS), TestTone())
        session = CallSession(cid, peer, domain, stt, tts, folder, idle_seconds=8)
        return session

    markers = folder / "completed"
    markers.mkdir(mode=0o750)
    listener = Listener(factory, 2, markers)
    server = await asyncio.start_server(listener.serve, "127.0.0.1", 0, limit=8192)
    cid = uuid4()
    reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])

    async def send(kind, value):
        writer.write(packet(kind, value))
        await writer.drain()

    async def drain():
        nonlocal terminal
        while True:
            kind, _ = await read_packet(reader, 70)
            if kind in (BYE, FAIL):
                terminal = kind
                return

    async def speech(pcm):
        for index in range(0, len(pcm), FRAME_BYTES):
            await send(PCM8, pcm[index:index + FRAME_BYTES].ljust(FRAME_BYTES, b"\x00"))
            await asyncio.sleep(0.020)
        for _ in range(21):
            await send(PCM8, SILENCE)
            await asyncio.sleep(0.020)

    async def stage(value):
        await wait_for(lambda: session.stage == value and not session.pcm)

    drain_task = asyncio.create_task(drain())
    try:
        await send(IDENTIFIER, cid.bytes)
        await wait_for(lambda: session is not None and session.intake, 35)
        await speech(render_pcm(clip.read_bytes()) if clip else TONE * 8)
        if clip:
            await wait_for(lambda: bool(session.metrics.first_audio_ms) or drain_task.done(), 65)
            entered_booking = session.stage == "doctor"
            if not drain_task.done():
                await send(BYE, b"")
        else:
            await stage("doctor")
            await send(DTMF, b"1")
            await stage("slot")
            await send(DTMF, b"1")
            await stage("name")
            await speech(TONE * 8)
            await stage("age")
            for key in b"25#":
                await send(DTMF, bytes([key]))
            await stage("phone")
            for key in b"01000000000#":
                await send(DTMF, bytes([key]))
            await wait_for(lambda: session.confirm_ready)
            await speech(TONE * 8)  # A final ASR affirmative still cannot book.
            await wait_for(lambda: session.metrics.finalized == 3 and session.confirm_ready)
            with db.transaction("demo-a") as c:
                assert c.execute(select(s.bookings.c.id)).first() is None
                assert c.execute(select(s.sms.c.id)).first() is None
            await send(DTMF, b"1")
            await asyncio.wait_for(drain_task, 5)
            entered_booking = True
        await wait_for(lambda: not listener.inflight, 10)
        with db.transaction("demo-a") as c:
            row = c.execute(select(s.calls.c.outcome, s.calls.c.summary)).one()
            sms_status = c.scalar(select(s.sms.c.status))
            recording = c.execute(select(s.recordings.c.track, s.recordings.c.duration_ms)).one()
            transcript_count = len(c.execute(select(s.turns.c.id).where(s.turns.c.offset_ms.is_not(None))).all())
        if not clip:
            assert row.outcome == "BOOKED" and sms_status == "SIMULATED" and terminal == BYE
            assert (markers / f"{cid}.done").is_file()
        return {
            "profile": "local-providers" if clip else "test-doubles",
            "database": db.engine.dialect.name,
            "transport": "loopback AudioSocket peer",
            "booking_intent_reached": entered_booking,
            "outcome": row.outcome,
            "sms_status": sms_status,
            "recording_channels": recording.track,
            "recording_ms": recording.duration_ms,
            "timestamped_turns": transcript_count,
            "partials_ignored": session.metrics.partials,
            "final_utterances": session.metrics.finalized,
            "last_voiced_frame_or_key_to_first_frame_ms": session.metrics.first_audio_ms,
            "worker_process_peak_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
    finally:
        writer.close()
        await writer.wait_closed()
        drain_task.cancel()
        await asyncio.gather(drain_task, return_exceptions=True)
        server.close()
        await server.wait_closed()
        for task in listener.tasks.copy():
            task.cancel()
        await asyncio.gather(*listener.tasks.copy(), return_exceptions=True)
        db.engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clip", type=Path, help="Synthetic mono PCM16 WAV with a booking phrase; use actual local providers")
    parser.add_argument("--postgres", action="store_true", help="Use migrated disposable hospital_phase04_lab on loopback")
    args = parser.parse_args()
    if args.clip and (not args.clip.is_file() or args.clip.stat().st_size > 2_000_000):
        parser.error("Choose a local synthetic WAV up to 2 MB")
    runtime_url = None
    if args.postgres:
        value = os.getenv("PHASE04_LAB_RUNTIME_URL")
        if not value:
            parser.error("Set PHASE04_LAB_RUNTIME_URL for the disposable database")
        runtime_url = make_url(value)
        if (runtime_url.drivername, runtime_url.host, runtime_url.database, runtime_url.username) != (
            "postgresql+psycopg", "127.0.0.1", "hospital_phase04_lab", "bha_api"
        ) or runtime_url.query:
            parser.error("Use the local bha_api login and disposable hospital_phase04_lab database")
    with TemporaryDirectory() as folder:
        result = asyncio.run(call_lab(Path(folder), args.clip, runtime_url))
    print(json.dumps(result, indent=2))
    if not result["booking_intent_reached"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
