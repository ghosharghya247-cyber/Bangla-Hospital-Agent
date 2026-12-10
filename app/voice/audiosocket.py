"""Asterisk AudioSocket transport for an explicit loopback PBX route."""
import asyncio
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
import struct
from time import time
from uuid import UUID

from app.providers.local import ProviderUnavailable
from app.voice.media import FRAME_BYTES

BYE = 0x00
IDENTIFIER = 0x01
DTMF = 0x03
PCM8 = 0x10
FAIL = 0xFF
MAX_PAYLOAD = 8 * FRAME_BYTES
KEYS = frozenset(bytes((digit,)) for digit in b"0123456789*#")


def packet(kind, payload=b""):
    return struct.pack("!BH", kind, len(payload)) + payload


async def read_packet(reader, timeout):
    async with asyncio.timeout(timeout):
        kind, length = struct.unpack("!BH", await reader.readexactly(3))
        if length > MAX_PAYLOAD:
            raise ValueError("Oversized audio packet")
        return kind, await reader.readexactly(length)


class AudioSocket:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.pending = bytearray()

    async def identify(self):
        kind, payload = await read_packet(self.reader, 3)
        if kind != IDENTIFIER or len(payload) != 16:
            raise ValueError("Expected AudioSocket call UUID")
        return str(UUID(bytes=payload))

    async def receive(self):
        while len(self.pending) < FRAME_BYTES:
            # Silence-suppressed endpoints may send nothing during the greeting or ASR.
            # The session's idle and overall deadlines still apply.
            kind, payload = await read_packet(self.reader, 60)
            if kind == BYE and not payload:
                return "disconnect", b""
            if kind == DTMF and payload in KEYS:
                return "dtmf", payload.decode("ascii")
            if kind != PCM8 or not payload or len(payload) % 2:
                raise ValueError("Expected 8 kHz PCM16 or keypad input")
            self.pending.extend(payload)
        frame = self.pending[:FRAME_BYTES]
        del self.pending[:FRAME_BYTES]
        return "pcm", bytes(frame)

    async def write(self, kind, data=b""):
        self.writer.write(packet(kind, data))
        await asyncio.wait_for(self.writer.drain(), 1)

    async def send(self, pcm):
        await self.write(PCM8, pcm)

    async def finish(self, reason):
        if reason != "disconnect":
            with suppress(OSError, TimeoutError, ConnectionError):
                await self.write(BYE if reason == "complete" else FAIL)
        self.writer.close()
        with suppress(OSError, TimeoutError, ConnectionError):
            await asyncio.wait_for(self.writer.wait_closed(), 1)


@dataclass
class Listener:
    factory: object
    limit: int
    completion_dir: Path | None = None

    def __post_init__(self):
        self.active = set()
        self.inflight = 0
        self.tasks = set()

    def mark_complete(self, cid):
        if self.completion_dir is None:
            return
        # The PBX checks this private directory after AudioSocket returns. In
        # particular, TCP EOF alone is not proof of a completed call.
        moment = time()
        for marker in self.completion_dir.glob("*.done"):
            with suppress(FileNotFoundError):
                if marker.is_file() and moment - marker.stat().st_mtime > 300:
                    marker.unlink(missing_ok=True)
        (self.completion_dir / f"{cid}.done").touch(mode=0o640, exist_ok=False)

    async def serve(self, reader, writer):
        peer = AudioSocket(reader, writer)
        if self.inflight >= self.limit:
            await peer.finish("busy")
            return
        self.inflight += 1
        self.tasks.add(asyncio.current_task())
        reason = "failure"
        active = None
        try:
            cid = await peer.identify()
            if cid in self.active:
                return
            self.active.add(cid)
            active = cid
            outcome = await self.factory(cid, peer).run()
            if outcome == "complete":
                self.mark_complete(cid)
            reason = outcome
        except (ValueError, TimeoutError, EOFError, OSError, ProviderUnavailable):
            pass
        finally:
            if active is not None:
                self.active.discard(active)
            self.inflight -= 1
            self.tasks.discard(asyncio.current_task())
            await peer.finish(reason)
