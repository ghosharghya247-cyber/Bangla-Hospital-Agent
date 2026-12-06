"""Generate machine-synthesized Bengali and deterministic phone-band fixtures."""
import argparse
import io
import json
import math
import random
import struct
import wave
from pathlib import Path

from app.providers.config import LocalSettings
from app.providers.local import EspeakTTS, ProviderUnavailable

CASES = Path(__file__).resolve().parents[1] / "fixtures/voice/cases.json"
OUTPUT = Path(".local/voice-fixtures")
PROFILES = {"clean": 16000, "phone-noise": 8000}


def cases():
    return json.loads(CASES.read_text(encoding="utf-8"))


def write_wav(path, rate, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def read_samples(data):
    with wave.open(io.BytesIO(data), "rb") as wav:
        if wav.getnchannels() != 1:
            raise ValueError("Fixture synthesizer must return mono PCM16")
        return wav.getframerate(), [n for (n,) in struct.iter_unpack("<h", wav.readframes(wav.getnframes()))]


def render(samples, source_rate, profile, *, seed):
    rate = PROFILES[profile]
    ratio = source_rate / rate
    rng = random.Random(seed)
    filtered = []
    for index in range(round(len(samples) / ratio)):
        start = int(index * ratio)
        end = max(start + 1, int((index + 1) * ratio))
        bucket = samples[start:end]
        value = sum(bucket) / len(bucket)
        if profile == "phone-noise":
            # Mild narrowband shaping, fixed hum and deterministic broadband noise.
            previous = samples[max(start - 3, 0)]
            value = value * 0.75 + (value - previous) * 0.2
            value += 240 * math.sin(2 * math.pi * 200 * index / rate) + rng.randint(-700, 700)
        filtered.append(max(-32768, min(32767, round(value))))
    return rate, filtered


def generate(output, *, controls_only=False):
    voice = EspeakTTS(LocalSettings.from_env())
    rows = cases()
    if not controls_only:
        voice.check()
    for seed, case in enumerate(rows):
        text = case["text"]
        if text and controls_only:
            continue
        source_rate, samples = read_samples(voice.synthesize(text)) if text else (16000, [0] * 16000)
        if text and not any(samples):
            raise ValueError(f"Empty synthesized fixture {case['id']}")
        for profile in PROFILES:
            rate, result = render(samples, source_rate, profile, seed=seed)
            write_wav(output / profile / f"{case['id']}.wav", rate, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--controls-only", action="store_true")
    args = parser.parse_args()
    try:
        generate(args.out, controls_only=args.controls_only)
    except (ProviderUnavailable, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(f"WAV fixtures generated under {args.out}")


if __name__ == "__main__":
    main()
