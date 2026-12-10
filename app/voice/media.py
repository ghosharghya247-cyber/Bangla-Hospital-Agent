"""Bounded audio, endpoint detection and private stereo capture."""
import io
import math
import os
import struct
import sys
import wave
from array import array
from collections import deque
from pathlib import Path
from tempfile import NamedTemporaryFile

RATE = 8000
BROWSER_RATE = 16000
FRAME_MS = 20
FRAME_SAMPLES = RATE * FRAME_MS // 1000
FRAME_BYTES = 2 * FRAME_SAMPLES
SILENCE = bytes(FRAME_BYTES)


def decode_g711(payload: bytes, codec: str) -> bytes:
    """Decode G.711 at a media boundary that has not already decoded it."""
    if len(payload) > 8 * FRAME_SAMPLES or codec not in {"ulaw", "alaw"}:
        raise ValueError("Invalid narrowband frame")

    def sample(code):
        if codec == "ulaw":
            code ^= 0xFF
            value = (((code & 15) << 3) + 132) << ((code >> 4) & 7)
            return 132 - value if code & 128 else value - 132
        code ^= 0x55
        segment = (code >> 4) & 7
        value = ((code & 15) << 4) + (8 if segment == 0 else 264)
        if segment > 1:
            value <<= segment - 1
        return value if code & 128 else -value

    return struct.pack(f"<{len(payload)}h", *(sample(value) for value in payload))


def wav_bytes(pcm, rate=RATE):
    file = io.BytesIO()
    with wave.open(file, "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(pcm)
    return file.getvalue()


def render_pcm(wav, *, target_rate=RATE):
    with wave.open(io.BytesIO(wav), "rb") as source:
        rate = source.getframerate()
        if not 8000 <= rate <= 48000 or source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError("Unsupported reply WAV")
        if not 0 < source.getnframes() <= rate * 30:
            raise ValueError("Reply WAV outside length limit")
        samples = array("h", source.readframes(source.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        raise ValueError("Empty reply WAV")
    if rate != target_rate:
        converted = array("h")
        for index in range(len(samples) * target_rate // rate):
            start = index * rate // target_rate
            end = max(start + 1, (index + 1) * rate // target_rate)
            converted.append(sum(samples[start:end]) // (end - start))
        samples = converted
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


class Endpointer:
    """Energy baseline for the lab. Requires three voiced frames and 400 ms of quiet."""
    def __init__(self, *, threshold=550, max_frames=400, rate=RATE, quiet_ms=400):
        self.threshold = threshold
        self.max_frames = max_frames
        self.frame_samples = rate * FRAME_MS // 1000
        self.quiet_frames = quiet_ms // FRAME_MS
        self.reset()

    def reset(self):
        self.preroll = deque(maxlen=5)
        self.frames = []
        self.voiced = self.quiet = 0
        self.active = False

    def feed(self, frame):
        if len(frame) != self.frame_samples * 2:
            raise ValueError("Expected 20 ms of mono PCM16")
        values = struct.unpack(f"<{self.frame_samples}h", frame)
        voiced = math.sqrt(sum(value * value for value in values) / self.frame_samples) >= self.threshold
        if not self.active:
            self.preroll.append(frame)
            self.voiced = self.voiced + 1 if voiced else 0
            if self.voiced < 3:
                return False, None
            self.active = True
            self.frames.extend(self.preroll)
            return True, None
        self.frames.append(frame)
        self.quiet = 0 if voiced else self.quiet + 1
        if self.quiet >= self.quiet_frames:
            pcm = b"".join(self.frames[:-self.quiet + 3])
            self.reset()
            return False, pcm
        if len(self.frames) >= self.max_frames:
            self.reset()
            return False, b""  # Reject a truncated turn instead of interpreting it.
        return False, None


class Recording:
    """Timeline-aligned caller/agent channels with a fixed per-call memory cap."""
    def __init__(self, max_seconds, *, rate=RATE):
        self.rate = rate
        self.limit = max_seconds * rate * 2
        self.channels = [bytearray(), bytearray()]

    def add(self, channel, pcm, offset_ms):
        track = self.channels[channel]
        start = max(len(track), max(0, offset_ms) * self.rate // 1000 * 2)
        if start >= self.limit:
            return
        track.extend(bytes(start - len(track)))
        track.extend(pcm[:self.limit - start])

    def save(self, root: Path, tenant: str, cid: str):
        if not any(self.channels):
            return None
        folder = root / tenant
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if folder.is_symlink():
            raise ValueError("Private recording directory cannot be a symlink")
        key = f"{cid}.wav"
        length = max(map(len, self.channels))
        mixed = bytearray(length * 2)
        for offset, channel in zip((0, 2), self.channels):
            mixed[offset:4 * (len(channel) // 2):4] = channel[0::2]
            mixed[offset + 1:4 * (len(channel) // 2):4] = channel[1::2]
        with NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as file:
            temp = Path(file.name)
        try:
            with wave.open(str(temp), "wb") as output:
                output.setparams((2, 2, self.rate, 0, "NONE", "not compressed"))
                output.writeframes(mixed)
            os.replace(temp, folder / key)
        finally:
            temp.unlink(missing_ok=True)
        return key, length * 1000 // (self.rate * 2)
