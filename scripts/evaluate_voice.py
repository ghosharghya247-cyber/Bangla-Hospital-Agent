"""Measure local voice adapters against the synthetic fixture manifest."""
import argparse
import base64
import hashlib
import json
import math
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from collections import Counter
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from app.audio import validate_pcm16
from app.bangla import normalize_date, normalize_digits, normalize_number, normalize_phone, recognize_confirmation
from app.intent import RuleIntent, safety_reason
from app.providers.config import LocalSettings
from app.providers.local import EspeakTTS, LocalProviders, OllamaIntent, ProviderUnavailable, WhisperSTT, run_local
from scripts.indicconformer import IndicConformer
from scripts.voice_fixtures import CASES, OUTPUT, PROFILES, cases


def normalized_words(text):
    text = "".join(" " if unicodedata.category(char).startswith("P") else char for char in text)
    return normalize_digits(text).casefold().split()


def edit_distance(reference, actual):
    row = list(range(len(actual) + 1))
    for i, expected in enumerate(reference, start=1):
        next_row = [i]
        for j, token in enumerate(actual, start=1):
            next_row.append(min(row[j] + 1, next_row[j - 1] + 1, row[j - 1] + (expected != token)))
        row = next_row
    return row[-1]


def entity_matches(entity, text):
    kind, expected = entity["kind"], entity["value"]
    text = normalize_digits(text).rstrip("।.").rstrip()
    if kind == "phrase":
        return normalized_words(text) == normalized_words(expected)
    if kind == "number":
        return normalize_number(text) == expected
    if kind == "fee":
        return normalize_number(text.removeprefix("৳").removesuffix("টাকা")) == expected
    if kind == "phone":
        return normalize_phone(text) == expected
    if kind == "date":
        found = normalize_date(text)
        return found is not None and found.isoformat() == expected
    raise ValueError(f"Unknown fixture entity kind {kind}")


def transcript_scores(pairs):
    word_errors = words = char_errors = chars = 0
    entities = correct = confirmation = confirm_correct = false_yes = silence = silence_fp = 0
    for fixture, text in pairs:
        reference = normalized_words(fixture["text"])
        actual = normalized_words(text)
        if reference:
            word_errors += edit_distance(reference, actual)
            words += len(reference)
            ref_chars = "".join(reference)
            actual_chars = "".join(actual)
            char_errors += edit_distance(ref_chars, actual_chars)
            chars += len(ref_chars)
        else:
            silence += 1
            silence_fp += bool(actual)
        if "entity" in fixture:
            entities += 1
            correct += entity_matches(fixture["entity"], text)
        if "confirmation" in fixture:
            confirmation += 1
            decision = recognize_confirmation(text)
            confirm_correct += decision == fixture["confirmation"]
            false_yes += decision == "yes" and fixture["confirmation"] != "yes"
    return {
        "wer": word_errors / words if words else None,
        "cer": char_errors / chars if chars else None,
        "exact_entity": [correct, entities],
        "confirmation": [confirm_correct, confirmation],
        "false_affirmatives": false_yes,
        "silence_or_noise_false_positives": [silence_fp, silence],
    }


def latency(samples):
    if not samples:
        return None
    samples = sorted(samples)
    return {
        "n": len(samples),
        "p50_ms": statistics.median(samples) * 1000,
        "p90_ms": samples[math.ceil(len(samples) * 0.9) - 1] * 1000,
    }


@contextmanager
def sample_vram(result):
    binary = shutil.which("nvidia-smi")
    result["peak_vram"] = None
    if not binary:
        yield
        return
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.Popen(
                [binary, "--query-gpu=index,name,memory.used,memory.total",
                 "--format=csv,noheader,nounits", "--loop-ms=100"],
                stdout=output, stderr=subprocess.DEVNULL,
            )
        except OSError:
            yield
            return
        try:
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            output.seek(0)
            devices = {}
            for line in output.read().decode("utf-8", "replace").splitlines():
                parts = [field.strip() for field in line.split(",")]
                if len(parts) == 4 and all(parts[i].isdigit() for i in (0, 2, 3)):
                    index, name, used, total = parts
                    entry = devices.setdefault(index, {
                        "name": name, "total_mib": int(total), "first_sample_mib": int(used),
                        "peak_used_mib": 0, "samples": 0,
                    })
                    entry["peak_used_mib"] = max(entry["peak_used_mib"], int(used))
                    entry["samples"] += 1
            result["peak_vram"] = devices or None


def evaluate_intent(provider, rows, repeat, result):
    misses, errors, samples = Counter(), [], []
    correct = eligible = 0
    for _ in range(repeat):
        for row in rows:
            if not row["text"]:
                continue
            eligible += 1
            start = time.perf_counter()
            try:
                intent = provider.classify(row["text"])
            except ProviderUnavailable as exc:
                errors.append({"id": row["id"], "error": str(exc)})
                continue
            samples.append(time.perf_counter() - start)
            if intent == row["intent"]:
                correct += 1
            else:
                misses[(row["id"], row["intent"], intent)] += 1
    mismatches = [
        {"id": case_id, "expected": expected, "predicted": predicted, "count": count}
        for (case_id, expected, predicted), count in misses.items()
    ]
    result.update(accuracy=[correct, eligible], mismatches=mismatches, errors=errors, latency=latency(samples))


def evaluate_stt(provider, rows, args, result, *, weights_file="model.bin"):
    snapshot = provider.check()
    with (snapshot / weights_file).open("rb") as weights:
        result["weights_sha256"] = hashlib.file_digest(weights, "sha256").hexdigest()
    if args.clip is not None:
        evaluate_clip(provider, args, result)
        return
    available, missing = {}, []
    for profile in args.profile or PROFILES:
        available[profile] = []
        for row in rows:
            path = args.fixtures / profile / f"{row['id']}.wav"
            if not path.is_file():
                missing.append(f"{profile}/{path.name}")
                continue
            data = path.read_bytes()
            validate_pcm16(data)
            available[profile].append((row, data))
    result["missing_wavs"] = missing
    result["fixture_sha256"] = {
        f"{profile}/{row['id']}.wav": hashlib.sha256(data).hexdigest()
        for profile, inputs in available.items() for row, data in inputs
    }
    result["profiles"] = {}
    errors = []
    for profile, inputs in available.items():
        print(f"{profile}: measuring {len(inputs) * args.repeat} clips", file=sys.stderr)
        pairs, samples = [], []
        for _ in range(args.repeat):
            for row, data in inputs:
                start = time.perf_counter()
                try:
                    text = provider.transcribe(data)
                except (ProviderUnavailable, ValueError) as exc:
                    errors.append({"profile": profile, "id": row["id"], "error": str(exc)})
                    continue
                samples.append(time.perf_counter() - start)
                pairs.append((row, text))
        scores = transcript_scores(pairs)
        scores.update(latency=latency(samples), attempted=len(inputs) * args.repeat)
        booking = [text for row, text in pairs if row["intent"] == "book"]
        classifier = RuleIntent()
        scores["booking_intent"] = [sum(classifier.classify(text) == "book" for text in booking), len(booking)]
        scores["mismatches"] = [
            {"id": row["id"], "transcript": text} for row, text in pairs
            if normalized_words(row["text"]) != normalized_words(text)
        ]
        result["profiles"][profile] = scores
    result["errors"] = errors


def read_clip(path):
    with path.open("rb") as source:
        data = source.read(2_000_001)
    if not 0 < len(data) <= 2_000_000:
        raise ValueError("Choose a synthetic audio clip up to 2 MB")
    return data


def evaluate_clip(provider, args, result):
    data = read_clip(args.clip)
    result["clip_sha256"] = hashlib.sha256(data).hexdigest()
    observations, errors, samples = [], [], []
    for _ in range(args.repeat):
        start = time.perf_counter()
        try:
            text = provider.transcribe(data)
        except (ProviderUnavailable, ValueError) as exc:
            errors.append(str(exc))
            continue
        samples.append(time.perf_counter() - start)
        observations.append(text)
    result.update(transcripts=observations, latency=latency(samples), errors=errors)
    if args.reference is not None:
        result["scores"] = transcript_scores([({"text": args.reference}, text) for text in observations])
        expected = normalized_words(args.reference)
        result["exact_text"] = [sum(normalized_words(text) == expected for text in observations), len(observations)]


def evaluate_tts(provider, rows, args, result):
    result["version"] = run_local([provider.check(), "--version"], 5).decode().strip()
    prompts = [row for row in rows if "entity" in row or row["id"] in {"booking", "code-switch"}]
    errors, samples = [], []
    for _ in range(args.repeat):
        for row in prompts:
            start = time.perf_counter()
            try:
                audio = provider.synthesize(row["text"])
            except ProviderUnavailable as exc:
                errors.append({"id": row["id"], "error": str(exc)})
                continue
            samples.append(time.perf_counter() - start)
            args.tts_out.mkdir(parents=True, exist_ok=True)
            (args.tts_out / f"{row['id']}.wav").write_bytes(audio)
    result.update(latency=latency(samples), errors=errors, human_assessment=None)


def verify_upload(settings, args, result):
    from fastapi.testclient import TestClient

    from app.main import create_app

    stt, tts = WhisperSTT(settings), EspeakTTS(settings)
    stt.check()
    tts.check()
    path = args.clip or args.fixtures / "clean" / "booking.wav"
    if not path.is_file() and args.clip is None:
        raise ProviderUnavailable("Generate the synthetic booking WAV first")
    data = read_clip(path)
    result["clip_sha256"] = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory() as folder:
        app = create_app(f"sqlite:///{Path(folder) / 'voice.db'}", providers=LocalProviders(stt=stt, tts=tts))
        with TestClient(app) as client:
            call = client.post("/api/calls").json()
            call_path = f"/api/calls/{call['call_id']}"
            started = time.perf_counter()
            response = client.post(f"{call_path}/audio", json={
                "audio_base64": base64.b64encode(data).decode(),
            })
            result.update(http_status=response.status_code, upload_ms=(time.perf_counter() - started) * 1000)
            if response.status_code != 200:
                raise ProviderUnavailable("The audio route rejected the synthetic fixture")
            body = response.json()
            result.update(dialogue_stage=body["stage"], recognized=body["recognized"])
            if not body.get("wav_base64"):
                raise ProviderUnavailable("Audio route did not return a reply WAV")
            validate_pcm16(base64.b64decode(body["wav_base64"], validate=True))
            result["reply_wav_valid"] = True
            if body["stage"] != "doctor":
                result["errors"] = ["The recognized booking fixture did not reach doctor selection"]
                return
            verify_typed_booking(client, call_path, call["call_id"], result)


def verify_typed_booking(client, call_path, call_id, result):
    for message, stage, outcome in (
        ("১", "slot", "OPEN"), ("১", "name", "OPEN"), ("নমুনা রোগী", "age", "OPEN"),
        ("২৫", "phone", "OPEN"), ("০১০০০০০০০০০", "confirm", "OPEN"),
        ("হ্যাঁ কিন্তু বুক করবেন না", "confirm", "OPEN"), ("হ্যাঁ", "done", "BOOKED"),
    ):
        if outcome == "BOOKED":
            if any(client.get(f"/api/{path}").json() != [] for path in ("bookings", "sms")):
                raise ProviderUnavailable("Booking or SMS appeared before typed confirmation")
            result["pre_confirmation_empty"] = True
        response = client.post(f"{call_path}/turn", json={"text": message})
        body = response.json()
        if response.status_code != 200 or (body.get("stage"), body.get("outcome")) != (stage, outcome):
            raise ProviderUnavailable(f"Typed booking continuation did not reach {stage}/{outcome}")
    bookings = client.get("/api/bookings").json()
    sms = client.get("/api/sms").json()
    if (
        len(bookings) != 1 or bookings[0]["call_id"] != call_id or bookings[0]["serial"] != 1
        or len(sms) != 1 or sms[0]["booking_id"] != bookings[0]["id"] or sms[0]["status"] != "SIMULATED"
    ):
        raise ProviderUnavailable("Typed confirmation did not produce one booking and its simulated SMS")
    result.update(booking_outcome="BOOKED", serial=bookings[0]["serial"], sms_status=sms[0]["status"])


def package_version(package):
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["all", "rules", "stt", "ollama", "tts", "upload"], default="all")
    parser.add_argument("--fixtures", type=Path, default=OUTPUT)
    parser.add_argument("--clip", type=Path, help="Use one local synthetic audio file with --stage stt or upload")
    parser.add_argument("--reference", help="Expected transcript for --clip")
    parser.add_argument("--case", action="append", help="Limit STT to this manifest case; repeat to select more")
    parser.add_argument("--profile", choices=tuple(PROFILES), action="append", help="Limit STT to one fixture profile")
    parser.add_argument("--indicconformer-dir", type=Path, help="Use a local IndicConformer int8 ONNX snapshot for STT")
    parser.add_argument("--tts-out", type=Path, default=Path(".local/voice-listening"))
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.clip is not None and args.stage not in {"stt", "upload"}:
        parser.error("--clip requires --stage stt or upload")
    if args.reference is not None and (args.clip is None or args.stage != "stt"):
        parser.error("--reference requires --stage stt and --clip")
    if (args.case or args.profile or args.indicconformer_dir) and args.stage != "stt":
        parser.error("--case, --profile and --indicconformer-dir require --stage stt")
    if (args.case or args.profile) and args.clip:
        parser.error("--case and --profile apply to the fixture corpus only")
    settings = LocalSettings.from_env()
    rows = cases()
    if args.case:
        unknown = set(args.case) - {row["id"] for row in rows}
        if unknown:
            parser.error("Unknown fixture IDs: " + ", ".join(sorted(unknown)))
        rows = [row for row in rows if row["id"] in args.case]
    report = {
        "host": platform.platform(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "repeat": args.repeat,
        "manifest_sha256": hashlib.sha256(CASES.read_bytes()).hexdigest(),
        "safety_keyword_matches": sum(bool(safety_reason(row["text"])) for row in rows),
        "stages": {},
    }
    blocked = False
    if args.stage in {"all", "rules"}:
        report["stages"]["rules"] = result = {}
        evaluate_intent(RuleIntent(), rows, args.repeat, result)
    for stage in ("stt", "ollama", "tts", "upload"):
        if args.stage not in {"all", stage}:
            continue
        report["stages"][stage] = result = {}
        try:
            with sample_vram(result):
                if stage == "stt" and args.indicconformer_dir is not None:
                    result.update(device="cpu", compute_type="int8",
                                  model_dir=str(args.indicconformer_dir),
                                  onnx_asr=package_version("onnx-asr"),
                                  onnxruntime=package_version("onnxruntime"))
                    evaluate_stt(IndicConformer(args.indicconformer_dir), rows, args, result,
                                 weights_file="model.int8.onnx")
                elif stage == "stt":
                    result.update(device=settings.whisper_device, compute_type=settings.whisper_compute_type,
                                  without_timestamps=settings.whisper_without_timestamps,
                                  model_dir=str(settings.whisper_model_dir),
                                  faster_whisper=package_version("faster-whisper"),
                                  ctranslate2=package_version("ctranslate2"))
                    evaluate_stt(WhisperSTT(settings), rows, args, result)
                elif stage == "ollama":
                    provider = OllamaIntent(settings)
                    result["model"] = settings.ollama_model
                    result["model_info"] = provider.model_info()
                    result["version"] = provider.request("GET", "/api/version")["version"]
                    evaluate_intent(provider, rows, args.repeat, result)
                elif stage == "tts":
                    evaluate_tts(EspeakTTS(settings), rows, args, result)
                else:
                    verify_upload(settings, args, result)
        except (ProviderUnavailable, ValueError, OSError, EOFError, wave.Error) as exc:
            result.update(status="blocked", reason=str(exc))
        else:
            result["status"] = "incomplete" if result.get("errors") or result.get("missing_wavs") else "measured"
        blocked |= result["status"] != "measured"
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 2 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
