"""Async orchestration for one synthetic call."""
import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
import logging
from time import monotonic
import unicodedata

from app.providers.local import ProviderUnavailable
from app.voice.media import Endpointer, FRAME_MS, RATE, Recording

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Input:
    kind: str
    value: bytes | str = ""
    version: int = 0
    offset: int = 0
    started_at: int | None = None


@dataclass
class Metrics:
    finalized: int = 0
    partials: int = 0
    interruptions: int = 0
    first_audio_ms: list[float] = field(default_factory=list)


async def database_call(function, *args, **kwargs):
    # A cancellation must not leave a write racing the cleanup transaction.
    job = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        with suppress(Exception):
            await job
        raise


def has_devanagari_text(text):
    """Discard wrong-script words while allowing Bangla's shared danda punctuation."""
    return any(
        ("\u0900" <= character <= "\u097f" or "\ua8e0" <= character <= "\ua8ff")
        and unicodedata.category(character)[0] in "LM"
        for character in text
    )


class CallSession:
    def __init__(self, cid, peer, domain, stt, tts, root, *, max_seconds=180, idle_seconds=8,
                 observer=None, rate=RATE, quiet_ms=400):
        self.cid, self.peer, self.domain, self.stt, self.tts = cid, peer, domain, stt, tts
        self.root = root
        self.max_seconds, self.idle_seconds = max_seconds, idle_seconds
        self.started = monotonic()
        self.metrics = Metrics()
        self.rate = rate
        self.frame_bytes = rate * FRAME_MS // 1000 * 2
        self.silence = bytes(self.frame_bytes)
        self.recording = Recording(max_seconds, rate=rate) if root is not None else None
        self.observer = observer
        self.vad = Endpointer(rate=rate, quiet_ms=quiet_ms)
        self.events = asyncio.Queue(maxsize=2)
        self.version = 0
        self.stage = "intent"
        self.outcome = "OPEN"
        self.confirm_ready = False
        self.text_ready = False
        self.confirmation_reply = ""
        self.intake = False
        self.playing = None
        self.recognizing = None
        self.pcm = b""
        self.cursor = 0
        self.delivered = asyncio.Event()
        self.first_frame_after = None
        self.last_voice_offset = 0
        self.voice_started_at = 0
        self.digits = ""

    def offset(self):
        return int((monotonic() - self.started) * 1000)

    def notify(self, kind, **data):
        if self.observer is not None:
            self.observer.notify(kind, **data)

    async def transmitter(self):
        # AudioSocket uses paced frames. The browser schedules each full reply locally.
        loop = asyncio.get_running_loop()
        tick = loop.time()
        while True:
            end = self.cursor + self.frame_bytes if self.observer is None else len(self.pcm)
            chunk = self.pcm[self.cursor:end]
            current = self.version
            if self.observer is None:
                frame = chunk.ljust(self.frame_bytes, b"\x00") if chunk else self.silence
                await self.peer.send(frame)
            else:
                await self.peer.send(chunk)
            if chunk:
                if self.recording is not None:
                    self.recording.add(1, chunk, self.offset())
                if self.first_frame_after is not None and self.cursor == 0:
                    self.metrics.first_audio_ms.append(self.offset() - self.first_frame_after)
                if current == self.version:
                    self.cursor += len(chunk)
                    if self.cursor == len(self.pcm):
                        self.delivered.set()
            tick = max(tick + FRAME_MS / 1000, loop.time())
            await asyncio.sleep(tick - loop.time())

    def interrupt(self):
        self.version += 1
        self.confirm_ready = False
        self.text_ready = False
        if self.playing and not self.playing.done():
            self.metrics.interruptions += 1
            self.playing.cancel()
        if self.recognizing and not self.recognizing.done():
            self.recognizing.cancel()
        self.pcm = b""
        self.cursor = 0
        self.notify("flush")

    def enqueue(self, event):
        if self.events.full():
            self.events.get_nowait()
        self.events.put_nowait(event)

    async def receiver(self):
        while True:
            kind, value = await self.peer.receive()
            if kind == "disconnect":
                return "disconnect"
            if not self.intake:
                continue
            if kind == "pcm":
                if self.recording is not None:
                    self.recording.add(0, value, self.offset())
                began, utterance = self.vad.feed(value)
                if began:
                    self.digits = ""
                    self.interrupt()
                    self.notify("speech-detected")
                    self.voice_started_at = max(0, self.offset() - 40)
                if self.vad.active and self.vad.quiet == 0:
                    self.last_voice_offset = self.offset()
                if utterance is not None:
                    self.enqueue(Input("speech", utterance, self.version, self.last_voice_offset, self.voice_started_at))
            elif kind == "typed":
                if not self.text_ready:
                    continue
                self.vad.reset()
                self.interrupt()
                self.enqueue(Input(kind, value, self.version, self.offset()))
            elif kind in {"dtmf", "booking-key"}:
                if kind == "booking-key" and self.stage != "confirm":
                    continue
                # A second key invalidates any pending commit, but cannot turn a replay into confirmation.
                allowed = self.confirm_ready and not self.vad.active
                self.vad.reset()
                if value == "*":
                    kind, value = "staff", "human"
                    self.digits = ""
                elif self.stage == "confirm":
                    kind = "confirm" if allowed and value in {"1", "2"} else "replay"
                elif self.stage in {"age", "phone"}:
                    if value != "#":
                        if value in "0123456789" and len(self.digits) < 11:
                            self.digits += value
                        continue
                    kind, value, self.digits = "menu", self.digits, ""
                elif self.stage in {"doctor", "slot"} and value in "123456789":
                    kind = "menu"
                else:
                    continue
                self.interrupt()
                self.enqueue(Input(kind, value, self.version, self.offset()))

    async def play(self, reply, version, *, event_offset=None, arm=False):
        self.notify("speaking")
        pcm = await self.tts.synthesize(reply)
        if version != self.version:
            return
        if not pcm or len(pcm) > 30 * self.rate * 2 or len(pcm) % 2:
            raise ProviderUnavailable("Invalid local reply audio")
        self.first_frame_after = event_offset
        self.cursor = 0
        self.delivered.clear()
        self.pcm = pcm
        await self.delivered.wait()
        if self.observer is not None and version == self.version:
            await self.observer.wait_playback(len(pcm) / (self.rate * 2))
        if version == self.version:
            self.pcm = b""
            self.confirm_ready = arm
            self.text_ready = self.observer is not None and self.stage not in {"confirm", "done"}
            if self.stage != "done":
                self.notify("listening", confirm=arm)

    async def listen(self):
        while True:
            if self.playing and self.playing.done():
                if not self.playing.cancelled():
                    self.playing.result()
                self.playing = None
            try:
                wait = 0.1 if self.playing or self.vad.active else self.idle_seconds
                return await asyncio.wait_for(self.events.get(), wait)
            except TimeoutError:
                if not self.playing and not self.vad.active:
                    return Input("silence", version=self.version, offset=self.offset())

    async def recognize(self, event):
        if not event.value:
            return ""
        self.notify("transcribing")
        stream = self.stt.recognize(event.value)
        try:
            async with asyncio.timeout(50):
                async for result in stream:
                    if result.final:
                        self.metrics.finalized += 1
                        if len(result.text) <= 500 and not has_devanagari_text(result.text):
                            return result.text
                        return ""
                    self.metrics.partials += 1
        finally:
            await stream.aclose()
        return ""

    async def finish_interrupted_playback(self):
        if self.playing is None:
            return
        try:
            await self.playing
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
        self.playing = None

    async def converse(self, greeting):
        # Require the full disclosure before accepting or recording the caller.
        self.notify("turn", caller="", reply=greeting)
        await self.play(greeting, self.version)
        self.intake = True
        while True:
            event = await self.listen()
            if event.version != self.version:
                continue
            await self.finish_interrupted_playback()
            if event.version != self.version:
                continue
            if event.kind == "replay" and self.confirmation_reply:
                self.playing = asyncio.create_task(self.play(self.confirmation_reply, self.version, arm=True))
                continue
            if event.kind == "speech":
                self.recognizing = asyncio.create_task(self.recognize(event))
                try:
                    text = await self.recognizing
                except asyncio.CancelledError:
                    if asyncio.current_task().cancelling() or event.version == self.version:
                        raise
                    continue
                finally:
                    self.recognizing = None
            elif event.kind == "confirm":
                text = "হ্যাঁ" if event.value == "1" else "না"
            else:
                text = event.value
            if event.version != self.version:
                continue
            if event.kind == "speech" and not text:
                self.notify("recognition-missed")
            self.text_ready = False
            interpreted = None
            if self.domain.doctor_resolver is not None and self.stage in {"intent", "doctor"}:
                interpreted = await asyncio.to_thread(self.domain.interpret, self.cid, text)
                if event.version != self.version:
                    continue
            previous = self.stage
            result = await database_call(
                self.domain.turn, self.cid, text, self.offset(),
                caller_offset_ms=event.offset if event.started_at is None else event.started_at,
                confirm_key=event.kind == "confirm", interpreted=interpreted,
            )
            self.stage, self.outcome = result["stage"], result["outcome"]
            if self.stage == "confirm":
                if previous != "confirm":
                    self.confirmation_reply = result["reply"]
                result["reply"] = self.confirmation_reply
            if event.version != self.version and self.stage != "done":
                continue
            self.notify("turn", caller=text, reply=result["reply"])
            self.playing = asyncio.create_task(self.play(
                result["reply"], self.version, event_offset=event.offset, arm=self.stage == "confirm",
            ))
            if self.stage == "done":
                self.intake = False
                await self.playing
                return "staff" if result.get("transfer") else "complete"

    async def run(self):
        reason = "failure"
        workers = set()
        opened = False
        try:
            # Clock starts at TCP admission. The transmitter covers database setup and greeting.
            workers.add(asyncio.create_task(self.transmitter()))
            opening = asyncio.create_task(asyncio.to_thread(self.domain.open, self.cid))
            try:
                call = await asyncio.shield(opening)
            except asyncio.CancelledError:
                await opening
                opened = True
                raise
            opened = True
            workers.update((asyncio.create_task(self.receiver()), asyncio.create_task(self.converse(call["reply"]))))
            async with asyncio.timeout(self.max_seconds):
                done, _ = await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
                # If the caller has already gone, there is no live leg to transfer.
                outcomes = {task.result() for task in done}
                reason = "disconnect" if "disconnect" in outcomes else outcomes.pop()
        except TimeoutError:
            reason = "timeout"
        except (EOFError, ConnectionError):
            reason = "disconnect"
        except Exception as exc:
            logger.warning("Voice call ended with %s", type(exc).__name__)
        finally:
            if self.playing:
                workers.add(self.playing)
            for task in workers:
                task.cancel()
            if workers:
                await asyncio.gather(*workers, return_exceptions=True)
            if opened:
                try:
                    await database_call(self.domain.close, self.cid, reason, self.offset())
                    if self.recording is not None:
                        await database_call(self.domain.save_recording, self.cid, self.recording, self.root)
                except Exception as exc:
                    logger.warning("Voice cleanup failed with %s", type(exc).__name__)
        return reason
