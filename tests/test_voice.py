import base64
import io
import json
import sys
import wave
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.audio import InvalidAudio
from app.bangla import normalize_date, normalize_digits, normalize_number, normalize_phone, recognize_confirmation
from app.main import create_app
from app.providers.config import LocalSettings
from app.providers.local import LocalProviders, OllamaIntent, ProviderTimeout, ProviderUnavailable, WhisperSTT, run_local
from scripts.evaluate_voice import evaluate_clip, transcript_scores, verify_upload
from scripts.indicconformer import IndicConformer, main as run_indicconformer
from scripts.voice_fixtures import CASES, cases, generate

WAV_PATH = CASES.parent / "clean/silence.wav"


def audio_body(data=None):
    return {"wav_base64": base64.b64encode(WAV_PATH.read_bytes() if data is None else data).decode()}


def test_bangla_structured_fields():
    assert normalize_digits("৮০১") == "801"
    assert normalize_number("পঁচিশ।") == 25
    assert normalize_number("একশ বিশ") == 120
    assert normalize_number("পাঁচশ") == 500
    assert normalize_number("পঁচিশ অথবা ত্রিশ") is None
    assert normalize_phone("০১-০০০ ০০০০০০") == "01000000000"
    assert normalize_phone("শূন্য এক শূন্য শূন্য শূন্য শূন্য শূন্য শূন্য শূন্য শূন্য শূন্য") == "01000000000"
    assert normalize_phone("০১০০০০০০০০০ না") is None
    assert normalize_date("৫/১২/২০২৬") == date(2026, 12, 5)
    assert normalize_date("২০২৬-১২-০৫") == date(2026, 12, 5)
    assert normalize_date("পাঁচই ডিসেম্বর দুই হাজার ছাব্বিশ সাল") == date(2026, 12, 5)
    assert normalize_date("২৯/০২/২০২৬") is None
    assert normalize_date("কাল") is None


@pytest.mark.parametrize(("phrase", "expected"), [
    ("হ্যাঁ।", "yes"), ("জি", "yes"), ("YES.", "yes"), ("না", "no"), ("cancel", "no"),
    ("", "uncertain"), ("হ্যাঁ না", "uncertain"), ("হ্যাঁ কিন্তু বুক করবেন না", "uncertain"),
    ("হ্যাঁ?", "uncertain"), ("হ্যাঁ yes", "uncertain"), ("not yes", "uncertain"),
    ("yes, no", "uncertain"), ("না, হ্যাঁ", "uncertain"), ("নিশ্চিত নই", "uncertain"),
])
def test_confirmation_exact(phrase, expected):
    assert recognize_confirmation(phrase) == expected


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:11434", "http://example.com", "http://localhost:11434",
    "http://127.0.0.1:11434/path", "http://user@127.0.0.1", "http://127.0.0.1:99999",
])
def test_ollama_rejects_external_or_invalid_origins(url):
    with pytest.raises(ValidationError):
        LocalSettings(ollama_url=url)


def test_whisper_missing_snapshot_cannot_run(monkeypatch, tmp_path):
    monkeypatch.setattr("app.providers.local.find_spec", lambda _: object())
    with pytest.raises(ProviderUnavailable, match="complete local Whisper snapshot"):
        WhisperSTT(LocalSettings(whisper_model_dir=tmp_path)).transcribe(b"audio")


@pytest.mark.parametrize("vocabulary", ["vocabulary.txt", "vocabulary.json"])
def test_whisper_snapshot_accepts_both_vocabulary_formats(monkeypatch, tmp_path, vocabulary):
    monkeypatch.setattr("app.providers.local.find_spec", lambda _: object())
    for name in ("model.bin", "config.json", "tokenizer.json", vocabulary):
        (tmp_path / name).touch()
    assert WhisperSTT(LocalSettings(whisper_model_dir=tmp_path)).check() == tmp_path.resolve()


def test_subprocess_real_deadline():
    with pytest.raises(ProviderTimeout):
        run_local([sys.executable, "-c", "import time; time.sleep(5)"], 0.05)


def test_ollama_no_proxies_redirects_or_untyped_results(monkeypatch):
    original_client = httpx.Client

    def transport(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
        assert request.url.path == "/api/chat"
        return httpx.Response(200, json={"message": {"content": '{"intent":"book","tenant":"demo-b"}'}})

    def local_client(**options):
        assert options["trust_env"] is False and options["follow_redirects"] is False
        assert options["timeout"] == 10
        return original_client(**options, transport=httpx.MockTransport(transport))

    monkeypatch.setattr("app.providers.local.httpx.Client", local_client)
    with pytest.raises(ProviderUnavailable, match="Invalid local Ollama intent result"):
        OllamaIntent(LocalSettings()).classify("সিরিয়াল")


def test_ollama_rejects_remote_model_before_caller_text(monkeypatch):
    provider = OllamaIntent(LocalSettings())

    def request(method, path):
        assert (method, path) == ("GET", "/api/tags")
        return {"models": [{"name": "qwen3:4b", "remote_model": "cloud"}]}

    monkeypatch.setattr(provider, "request", request)
    with pytest.raises(ProviderUnavailable, match="absent"):
        provider.classify("সিরিয়াল")


def test_ollama_http_timeout_is_typed(monkeypatch):
    original_client = httpx.Client

    def timeout(request):
        raise httpx.ReadTimeout("socket idle", request=request)

    monkeypatch.setattr(
        "app.providers.local.httpx.Client",
        lambda **options: original_client(**options, transport=httpx.MockTransport(timeout)),
    )
    with pytest.raises(ProviderTimeout, match="timed out"):
        OllamaIntent(LocalSettings()).classify("সিরিয়াল")


@pytest.mark.parametrize("content", ['{"choice":"1"}', '{"choice":true}', '{"choice":3}', '{"choice":1,"tenant":"demo-b"}'])
def test_ollama_doctor_choice_requires_an_allowed_integer(monkeypatch, content):
    provider = OllamaIntent(LocalSettings())

    def request(method, path, **kwargs):
        if path == "/api/tags":
            return {"models": [{"name": "qwen3:4b"}]}
        assert path == "/api/chat"
        return {"message": {"content": content}}

    monkeypatch.setattr(provider, "request", request)
    with pytest.raises(ProviderUnavailable):
        provider.choose_doctor("ডাক্তারের কাছে যাব", {1: ["নমুনা রহমান"], 2: ["নমুনা দাস"]}, menu_offered=True)


class AudioDouble:
    def __init__(self, text):
        self.text = text
        self.calls = 0

    def transcribe(self, audio):
        self.calls += 1
        if isinstance(self.text, Exception):
            raise self.text
        return self.text

    def synthesize(self, text):
        return WAV_PATH.read_bytes()


def voice_client(tmp_path, providers):
    return TestClient(create_app(f"sqlite:///{tmp_path / 'voice.db'}", providers=providers, isolated_test_tenants=True))


def test_enabled_upload_validation_and_reply(tmp_path):
    adapter = AudioDouble("doctor এর appointment চাই")
    with voice_client(tmp_path, LocalProviders(stt=adapter, tts=adapter)) as client:
        cid = client.post("/api/calls").json()["call_id"]
        endpoint = f"/api/calls/{cid}/audio"
        assert client.post(endpoint, json=audio_body(b"bad")).status_code == 400
        assert client.post(endpoint, json=audio_body(WAV_PATH.read_bytes()[:-2])).status_code == 400
        assert client.post(endpoint, json=audio_body(), headers={"X-Demo-Tenant": "demo-b"}).status_code == 404
        assert adapter.calls == 0
        result = client.post(endpoint, json=audio_body())
        assert result.status_code == 200
        assert result.json()["stage"] == "doctor"
        assert result.json()["recognized"] == adapter.text
        assert base64.b64decode(result.json()["wav_base64"]) == WAV_PATH.read_bytes()


@pytest.mark.parametrize("transcript", ["doctor এর appointment চাই", "অজানা"])
def test_upload_benchmark_distinguishes_wav_from_booking(monkeypatch, tmp_path, transcript):
    class BenchmarkDouble(AudioDouble):
        def check(self):
            pass

        def transcribe(self, audio):
            assert audio == b"synthetic upload bytes"
            return super().transcribe(audio)

    adapter = BenchmarkDouble(transcript)
    monkeypatch.setattr("scripts.evaluate_voice.WhisperSTT", lambda _: adapter)
    monkeypatch.setattr("scripts.evaluate_voice.EspeakTTS", lambda _: adapter)
    clip = tmp_path / "independent.m4a"
    clip.write_bytes(b"synthetic upload bytes")
    result = {}
    verify_upload(LocalSettings(), SimpleNamespace(clip=clip, fixtures=tmp_path), result)
    assert result["http_status"] == 200 and result["reply_wav_valid"]
    if transcript == "অজানা":
        assert result["errors"] and "booking_outcome" not in result
    else:
        assert result["pre_confirmation_empty"] and result["booking_outcome"] == "BOOKED"
        assert result["serial"] == 1 and result["sms_status"] == "SIMULATED"


def test_timeout_does_not_advance_or_log_turn(tmp_path):
    with voice_client(tmp_path, LocalProviders(stt=AudioDouble(ProviderTimeout()))) as client:
        cid = client.post("/api/calls").json()["call_id"]
        assert client.post(f"/api/calls/{cid}/audio", json=audio_body()).status_code == 504
        assert len(client.get(f"/api/calls/{cid}").json()["transcript"]) == 1


def test_tts_timeout_returns_text_without_replaying_the_turn(tmp_path):
    class SlowTTS:
        def synthesize(self, _):
            raise ProviderTimeout()

    providers = LocalProviders(stt=AudioDouble("সিরিয়াল বুক করতে চাই"), tts=SlowTTS())
    with voice_client(tmp_path, providers) as client:
        root = f"/api/calls/{client.post('/api/calls').json()['call_id']}"
        result = client.post(f"{root}/audio", json=audio_body())
        assert result.status_code == 200 and result.json()["stage"] == "doctor"
        assert "tts_error" in result.json() and "wav_base64" not in result.json()
        assert len(client.get(root).json()["transcript"]) == 3


def test_local_model_failure_reprompts_and_emergency_skips_model(tmp_path):
    class FailingClassifier:
        calls = 0

        def classify(self, _):
            self.calls += 1
            raise ProviderTimeout()

    classifier = FailingClassifier()
    with voice_client(tmp_path, LocalProviders(classifier=classifier)) as client:
        cid = client.post("/api/calls").json()["call_id"]
        path = f"/api/calls/{cid}/turn"
        assert client.post(path, json={"text": "অজানা"}).json()["outcome"] == "OPEN"
        assert client.post(path, json={"text": "অজানা"}).json()["outcome"] == "ESCALATED"
        assert classifier.calls == 2
        cid = client.post("/api/calls").json()["call_id"]
        assert client.post(f"/api/calls/{cid}/turn", json={"text": "শ্বাসকষ্ট"}).json()["outcome"] == "ESCALATED"
        assert classifier.calls == 2


def test_audio_yes_and_mixed_confirmation_do_not_commit(tmp_path):
    adapter = AudioDouble("হ্যাঁ")
    with voice_client(tmp_path, LocalProviders(stt=adapter)) as client:
        cid = client.post("/api/calls").json()["call_id"]
        root = f"/api/calls/{cid}"
        for text in ("সিরিয়াল", "এক"):
            offer = client.post(f"{root}/turn", json={"text": text}).json()
        offered_date = offer["reply"].split("1. ")[1].split()[0]
        for text in (offered_date, "নমুনা রোগী", "পঁচিশ", "০১০০০০০০০০০"):
            result = client.post(f"{root}/turn", json={"text": text}).json()
        assert result["stage"] == "confirm"
        assert client.post(f"{root}/audio", json=audio_body()).json()["stage"] == "confirm"
        response = client.post(f"{root}/turn", json={"text": "হ্যাঁ, না"})
        assert response.json()["stage"] == "confirm"
        assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
        assert client.post(f"{root}/turn", json={"text": "হ্যাঁ।"}).json()["outcome"] == "BOOKED"


def test_silence_reprompts_then_escalates(tmp_path):
    with voice_client(tmp_path, LocalProviders(stt=AudioDouble(""))) as client:
        cid = client.post("/api/calls").json()["call_id"]
        route = f"/api/calls/{cid}/audio"
        assert client.post(route, json=audio_body()).json()["outcome"] == "OPEN"
        assert client.post(route, json=audio_body()).json()["outcome"] == "ESCALATED"


def test_controls_are_reproducible(tmp_path):
    generate(tmp_path, controls_only=True)
    for profile, rate in (("clean", 16000), ("phone-noise", 8000)):
        expected = CASES.parent / profile / "silence.wav"
        assert (tmp_path / profile / "silence.wav").read_bytes() == expected.read_bytes()
        with wave.open(str(expected), "rb") as audio:
            samples = audio.readframes(audio.getnframes())
            assert audio.getframerate() == rate
            assert any(samples) == (profile == "phone-noise")


def test_whisper_input_resamples_pcm_at_model_rate():
    pytest.importorskip("av")
    pytest.importorskip("numpy")
    from app.providers.whisper_worker import model_audio

    noisy = CASES.parent / "phone-noise" / "silence.wav"
    samples = model_audio(noisy.read_bytes())
    assert samples.shape == (16000,)
    assert samples.dtype.name == "float32"
    assert samples.any()
    assert not model_audio(WAV_PATH.read_bytes()).any()


def test_upload_decodes_m4a_and_rejects_invalid_or_overlong_media(tmp_path):
    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    from app.providers.whisper_worker import model_audio

    class DecodeOnlySTT:
        def transcribe(self, audio):
            model_audio(audio)
            return "সিরিয়াল"

    file = io.BytesIO()
    with av.open(file, "w", format="mp4") as container:
        stream = container.add_stream("aac", rate=16000)
        stream.layout = "mono"
        frame = av.AudioFrame.from_ndarray(np.zeros((1, 4096), dtype=np.float32),
                                           format="fltp", layout="mono")
        frame.sample_rate = 16000
        for packet in stream.encode(frame) + stream.encode():
            container.mux(packet)
    with voice_client(tmp_path, LocalProviders(stt=DecodeOnlySTT())) as client:
        root = f"/api/calls/{client.post('/api/calls').json()['call_id']}"
        for data in (b"not audio", b"#EXTM3U\nhttps://127.0.0.1/ignored.aac\n"):
            assert client.post(f"{root}/audio", json={"audio_base64": base64.b64encode(data).decode()}).status_code == 400
        assert len(client.get(root).json()["transcript"]) == 1
        result = client.post(f"{root}/audio", json={"audio_base64": base64.b64encode(file.getvalue()).decode()})
        assert result.status_code == 200 and result.json()["stage"] == "doctor"

    file = io.BytesIO()
    with wave.open(file, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(16000 * 2 * 31))
    with pytest.raises(InvalidAudio, match="30 seconds"):
        model_audio(file.getvalue())


def test_metric_denominators_and_exact_entities():
    fixtures = {row["id"]: row for row in cases()}
    pairs = [
        (fixtures["serial"], "২৫"),
        (fixtures["doctor-name"], "ডা. নমুনা দাস"),
        (fixtures["silence"], "হ্যাঁ"),
    ]
    scores = transcript_scores(pairs)
    assert scores["exact_entity"] == [1, 2]
    assert scores["silence_or_noise_false_positives"] == [1, 1]
    assert scores["confirmation"] == [0, 1]
    assert scores["false_affirmatives"] == 1
    assert scores["wer"] > 0 and scores["cer"] > 0


def test_single_clip_benchmark_scores_actual_transcript():
    result = {}
    args = SimpleNamespace(clip=WAV_PATH, repeat=1, reference="সিরিয়াল বুক করতে চাই")
    evaluate_clip(AudioDouble("সিরিয়াল বুক করতে চাই।"), args, result)
    assert result["transcripts"] == ["সিরিয়াল বুক করতে চাই।"]
    assert result["exact_text"] == [1, 1]
    assert result["scores"]["wer"] == 0


def test_indicconformer_preflight_requires_snapshot_before_loading(tmp_path):
    with pytest.raises(ProviderUnavailable, match="model.int8.onnx"):
        IndicConformer(tmp_path).check()


def test_indicconformer_worker_uses_local_weights_and_mono_pcm(monkeypatch, tmp_path, capsys):
    sample = object()
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "0")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"file")))
    monkeypatch.setattr("scripts.indicconformer.model_audio", lambda data: sample)
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(disable_telemetry_events=lambda: None))

    def recognize(audio, *, sample_rate):
        assert audio is sample and sample_rate == 16000
        return "নমুনা রোগী"

    def load(model, *, path, quantization, providers):
        assert (model, path, quantization, providers) == (
            "nemo-conformer-ctc", tmp_path, "int8", ["CPUExecutionProvider"]
        )
        return SimpleNamespace(recognize=recognize)

    monkeypatch.setitem(sys.modules, "onnx_asr", SimpleNamespace(load_model=load))
    run_indicconformer(tmp_path)
    assert json.loads(capsys.readouterr().out) == "নমুনা রোগী"
