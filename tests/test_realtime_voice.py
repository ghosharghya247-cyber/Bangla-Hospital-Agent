import asyncio
import os
import struct
import sys
from uuid import uuid4
import wave

import pytest
from sqlalchemy import select

from app.foundation import schema_v1 as s
from app.providers.local import ProviderTimeout, ProviderUnavailable
from app.voice.audiosocket import BYE, FAIL, PCM8, AudioSocket, Listener, packet
from app.voice.domain import VoiceDialogue
from app.voice.media import Endpointer, FRAME_BYTES, SILENCE, decode_g711
from app.voice.providers import run
from app.voice.session import CallSession
from scripts.voice_lab import ScriptedSTT, TONE, TestTone, fixture_db, wait_for


class MemoryPeer:
    def __init__(self):
        self.queue = asyncio.Queue()
        self.sent = 0

    async def receive(self):
        return await self.queue.get()

    async def send(self, pcm):
        self.sent += sum(bool(value) for value in pcm)

    def utterance(self):
        for frame in (TONE,) * 8 + (SILENCE,) * 21:
            self.queue.put_nowait(("pcm", frame))

    def key(self, key):
        self.queue.put_nowait(("dtmf", key))

    def drop(self):
        self.queue.put_nowait(("disconnect", b""))


def make_call(tmp_path, db, transcript, *, tenant="demo-a", tts=None, idle=5):
    peer = MemoryPeer()
    session = CallSession(str(uuid4()), peer, VoiceDialogue(db, tenant, f"line-{tenant}"),
                          ScriptedSTT(transcript), tts or TestTone(), tmp_path, idle_seconds=idle)
    return peer, session


def test_endpoint_bounds_and_g711():
    detector = Endpointer(max_frames=8)
    for _ in range(2):
        assert detector.feed(TONE) == (False, None)
    assert detector.feed(TONE) == (True, None)
    for _ in range(4):
        assert detector.feed(TONE) == (False, None)
    assert detector.feed(TONE) == (False, b"")
    assert not detector.active
    assert decode_g711(b"\xff\x00", "ulaw") == struct.pack("<hh", 0, -32124)
    assert decode_g711(b"\xd5\x55", "alaw") == struct.pack("<hh", 8, -8)
    with pytest.raises(ValueError):
        decode_g711(bytes(1281), "ulaw")


def test_audiosocket_splits_pcm_and_rejects_bad_headers():
    async def check():
        reader = asyncio.StreamReader()
        call_id = uuid4()
        reader.feed_data(packet(1, call_id.bytes) + packet(PCM8, TONE * 2) + packet(3, b"1"))
        socket = AudioSocket(reader, None)
        assert await socket.identify() == str(call_id)
        assert await socket.receive() == ("pcm", TONE)
        assert await socket.receive() == ("pcm", TONE)
        assert await socket.receive() == ("dtmf", "1")
        reader.feed_data(struct.pack("!BH", PCM8, 65535))
        with pytest.raises(ValueError, match="Oversized"):
            await socket.receive()
    asyncio.run(check())


def test_pbx_completion_signal_requires_a_completed_call(tmp_path):
    class Writer:
        def __init__(self):
            self.output = []

        def write(self, data):
            self.output.append(data)

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

    class Call:
        async def run(self):
            return outcome

    async def check():
        nonlocal outcome
        listener = Listener(lambda _cid, _peer: Call(), 1, tmp_path)
        for outcome, expected in (("failure", FAIL), ("complete", BYE)):
            reader, writer = asyncio.StreamReader(), Writer()
            cid = uuid4()
            reader.feed_data(packet(1, cid.bytes))
            await listener.serve(reader, writer)
            assert writer.output == [packet(expected)]
            assert (tmp_path / f"{cid}.done").exists() == (outcome == "complete")

    outcome = None
    asyncio.run(check())


def test_barge_in_early_key_and_disconnect_release_hold(tmp_path):
    class LongTone(TestTone):
        async def synthesize(self, text):
            return TONE * (20 if "প্রস্তাবিত সিরিয়াল" in text else 3)

    async def check():
        db = fixture_db(tmp_path)
        peer, session = make_call(tmp_path, db, ("সিরিয়াল", "নমুনা রোগী", "হ্যাঁ", "হ্যাঁ"), tts=LongTone())
        task = asyncio.create_task(session.run())
        try:
            await wait_for(lambda: session.intake)
            peer.utterance()
            await wait_for(lambda: session.stage == "doctor" and bool(session.pcm))
            peer.key("1")  # Cuts the doctor menu.
            await wait_for(lambda: session.stage == "slot")
            peer.key("1")
            await wait_for(lambda: session.stage == "name")
            peer.utterance()
            await wait_for(lambda: session.stage == "age")
            for key in "25#":
                peer.key(key)
            await wait_for(lambda: session.stage == "phone")
            for key in "01000000000#":
                peer.key(key)
            await wait_for(lambda: session.stage == "confirm" and bool(session.pcm))
            peer.key("1")  # During read-back: replay only.
            await wait_for(lambda: session.confirm_ready)
            peer.utterance()  # A partial and a final speech affirmative: no booking.
            await wait_for(lambda: session.metrics.finalized == 3 and session.confirm_ready)
            peer.drop()
            assert await asyncio.wait_for(task, 3) == "disconnect"
            assert session.metrics.interruptions >= 2
            assert session.metrics.partials == 3
            with db.transaction("demo-a") as c:
                assert c.scalar(select(s.holds.c.state)) == "cancelled"
                assert c.scalar(select(s.bookings.c.id)) is None and c.scalar(select(s.sms.c.id)) is None
                assert c.scalar(select(s.calls.c.outcome)) == "DISCONNECTED"
                asset = c.execute(select(s.recordings.c.storage_key, s.recordings.c.track)).one()
                assert asset.track == "stereo"
                assert c.scalar(select(s.turns.c.offset_ms).where(s.turns.c.speaker == "caller").limit(1)) >= 0
            with wave.open(str(tmp_path / "demo-a" / asset.storage_key)) as recording:
                assert recording.getnchannels() == 2 and recording.getframerate() == 8000
                assert recording.getnframes() > FRAME_BYTES
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            db.engine.dispose()
    asyncio.run(check())


def test_overlapping_calls_keep_silence_and_provider_failure_isolated(tmp_path):
    class Fail:
        async def recognize(self, _):
            raise ProviderUnavailable("test failure")
            yield None

    async def check():
        db = fixture_db(tmp_path)
        caller_a, first = make_call(tmp_path, db, (), idle=0.12)
        caller_b, second = make_call(tmp_path, db, (), tenant="demo-b")
        second.stt = Fail()
        a, b = asyncio.create_task(first.run()), asyncio.create_task(second.run())
        try:
            await wait_for(lambda: first.intake and second.intake)
            caller_b.utterance()
            assert await asyncio.wait_for(b, 3) == "failure"
            assert await asyncio.wait_for(a, 3) == "staff"
            for tenant, expected in (("demo-a", "uncertain"), ("demo-b", "failure")):
                with db.transaction(tenant) as c:
                    row = c.execute(select(s.calls.c.outcome, s.calls.c.reason).where(
                        s.calls.c.hospital_id == tenant,
                    )).one()
                    assert tuple(row) == ("ESCALATED", expected)
                    assert c.scalar(select(s.requests.c.type).where(s.requests.c.hospital_id == tenant)) == expected
            assert caller_a.sent > 0 and caller_b.sent > 0
        finally:
            for task in (a, b):
                task.cancel()
            await asyncio.gather(a, b, return_exceptions=True)
            db.engine.dispose()
    asyncio.run(check())


def test_speech_worker_deadline_and_cancellation_reap_process(tmp_path):
    async def check():
        pid_file = tmp_path / "pid"
        cmd = [sys.executable, "-c",
               "from pathlib import Path; import os,sys,time; Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(15)",
               str(pid_file)]
        with pytest.raises(ProviderTimeout):
            await run(cmd, b"", 0.4)
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
        pid_file.unlink()
        task = asyncio.create_task(run(cmd, b"", 5))
        await wait_for(pid_file.is_file)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
        assert await run([sys.executable, "-c", "print('ready')"], b"", 2) == b"ready\n"
    asyncio.run(check())
