"""Benchmark-only adapter for the local Bengali IndicConformer int8 ONNX export."""
import json
import os
import sys
from importlib.util import find_spec
from pathlib import Path

from app.audio import InvalidAudio
from app.providers.local import ProviderUnavailable, run_local
from app.providers.whisper_worker import SAMPLE_RATE, model_audio


class IndicConformer:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()

    def check(self) -> Path:
        required = ("config.json", "model.int8.onnx", "vocab.txt")
        if not all((self.directory / name).is_file() for name in required):
            raise ProviderUnavailable("IndicConformer needs local config.json, model.int8.onnx and vocab.txt")
        if find_spec("onnx_asr") is None:
            raise ProviderUnavailable("Install the optional onnx-asr package to run IndicConformer")
        return self.directory

    def transcribe(self, audio: bytes) -> str:
        response = run_local(
            [sys.executable, "-m", "scripts.indicconformer", str(self.directory)],
            45,
            audio,
        )
        try:
            decoded = json.loads(response)
        except ValueError as exc:
            raise ProviderUnavailable("Invalid IndicConformer output") from exc
        if isinstance(decoded, dict) and isinstance(message := decoded.get("invalid_audio"), str):
            raise InvalidAudio(message)
        if not isinstance(decoded, str):
            raise ProviderUnavailable("Invalid IndicConformer output")
        return decoded.strip()


def main(directory: Path) -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        audio = model_audio(sys.stdin.buffer.read())
    except InvalidAudio as exc:
        print(json.dumps({"invalid_audio": str(exc)}))
        return

    import onnxruntime
    import onnx_asr

    onnxruntime.disable_telemetry_events()
    recognizer = onnx_asr.load_model(
        "nemo-conformer-ctc", path=directory, quantization="int8",
        providers=["CPUExecutionProvider"],
    )
    print(json.dumps(recognizer.recognize(audio, sample_rate=SAMPLE_RATE)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
