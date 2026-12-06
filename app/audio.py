"""Validation shared by the local upload route and audio tooling."""
import io
import wave

MAX_AUDIO_SECONDS = 30


class InvalidAudio(ValueError):
    pass


def validate_pcm16(data: bytes) -> None:
    with wave.open(io.BytesIO(data), "rb") as audio:
        frames = audio.getnframes()
        channels = audio.getnchannels()
        if (
            audio.getsampwidth() != 2
            or channels not in (1, 2)
            or not 8000 <= audio.getframerate() <= 48000
            or not 0 < frames <= MAX_AUDIO_SECONDS * audio.getframerate()
            or len(audio.readframes(frames)) != frames * channels * 2
        ):
            raise ValueError("Unsupported PCM16 WAV")
