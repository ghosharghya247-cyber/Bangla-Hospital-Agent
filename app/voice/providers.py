"""Async local speech subprocesses with deadlines and cancellation cleanup."""
import asyncio
from dataclasses import dataclass
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from app.providers.local import EspeakTTS, ProviderTimeout, ProviderUnavailable, WhisperSTT
from app.voice.media import RATE, render_pcm, wav_bytes


@dataclass(frozen=True)
class Recognition:
    text: str
    final: bool


async def run(command, data, timeout):
    spawn = asyncio.create_task(asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    ))
    try:
        process = await asyncio.shield(spawn)
    except asyncio.CancelledError:
        try:
            process = await spawn
        except OSError:
            pass
        else:
            await reap(process)
        raise
    except OSError as exc:
        raise ProviderUnavailable("Local speech worker unavailable") from exc
    try:
        output, _ = await asyncio.wait_for(process.communicate(data), timeout)
    except TimeoutError as exc:
        raise ProviderTimeout("Local speech deadline exceeded") from exc
    finally:
        await reap(process)
    if process.returncode:
        raise ProviderUnavailable("Local speech worker failed")
    return output


async def reap(process):
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await process.wait()


class Whisper:
    def __init__(self, settings, *, rate=RATE):
        adapter = WhisperSTT(settings)
        self.command = adapter.worker_command(adapter.check())
        self.timeout = settings.whisper_timeout_s
        self.rate = rate

    async def recognize(self, pcm):
        # Batch Whisper emits a final result. Other adapters may emit partials.
        raw = await run(self.command, wav_bytes(pcm, self.rate), self.timeout)
        try:
            text = json.loads(raw)
        except ValueError as exc:
            raise ProviderUnavailable("Invalid speech worker result") from exc
        if not isinstance(text, str):
            raise ProviderUnavailable("Invalid speech worker result")
        yield Recognition(text.strip(), final=True)


class Espeak:
    def __init__(self, settings, *, rate=RATE, words_per_minute=None):
        self.command = [EspeakTTS(settings).check(), "-v", "bn"]
        if words_per_minute is not None:
            self.command.extend(["-s", str(words_per_minute)])
        self.timeout = settings.espeak_timeout_s
        self.rate = rate

    async def synthesize(self, text):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "voice.wav"
            await run([*self.command, "-w", str(path), "--stdin"], text.encode(), self.timeout)
            return render_pcm(path.read_bytes(), target_rate=self.rate)


class Piper:
    def __init__(self, model, *, rate=RATE):
        model = model.expanduser().resolve()
        if model.suffix != ".onnx" or not model.is_file() or not model.with_suffix(".onnx.json").is_file():
            raise ProviderUnavailable("Piper needs a local .onnx model and its .onnx.json configuration.")
        if find_spec("piper") is None:
            raise ProviderUnavailable("Install piper-tts in the website's Python environment to use this voice.")
        self.model = model
        self.rate = rate

    async def synthesize(self, text):
        wav = await run([sys.executable, "-m", "app.voice.piper_worker", str(self.model)], text.encode(), 12)
        return render_pcm(wav, target_rate=self.rate)
