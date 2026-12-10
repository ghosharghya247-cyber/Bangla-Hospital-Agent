import json

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.voice.media import BROWSER_RATE, FRAME_MS, SILENCE
from scripts.voice_lab import ScriptedSTT, TONE, TestTone

LOCAL = "http://127.0.0.1:8000"


def demo(tmp_path, transcripts=()):
    return TestClient(
        create_app(f"sqlite:///{tmp_path / 'browser.db'}",
                   browser_voice_providers=(ScriptedSTT(transcripts), TestTone())),
        base_url=LOCAL,
        client=("127.0.0.1", 50000),
    )


def read_event(socket, target, *, acknowledge=True):
    for _ in range(80):
        event = socket.receive()
        if "bytes" in event:
            assert len(event["bytes"]) == BROWSER_RATE * FRAME_MS // 1000 * 2
        if "text" not in event:
            continue
        data = json.loads(event["text"])
        if data["type"] == "playback-end" and acknowledge:
            socket.send_json({"type": "played", "marker": data["marker"]})
        if data["type"] == target:
            return data
    raise AssertionError(f"Did not receive {target}")


def speak(socket):
    for frame in (TONE * 2,) * 8 + (SILENCE * 2,) * 31:
        socket.send_bytes(frame)


def test_browser_voice_rejects_disabled_and_cross_origin_connections(monkeypatch, tmp_path):
    monkeypatch.delenv("BROWSER_VOICE", raising=False)
    with demo(tmp_path) as client:
        assert client.get("/voice/status").json()["enabled"] is False
        with pytest.raises(WebSocketDisconnect) as rejection:
            with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}):
                pytest.fail("Mock-default server accepted a microphone connection")
        assert rejection.value.code == 1008
    monkeypatch.setenv("BROWSER_VOICE", "1")
    with demo(tmp_path) as client:
        with pytest.raises(WebSocketDisconnect) as rejection:
            with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": "http://example.test"}):
                pytest.fail("Cross-origin microphone connection was accepted")
        assert rejection.value.code == 1008


def test_configured_piper_voice_requires_local_model_files(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    monkeypatch.setenv("BROWSER_PIPER_MODEL", str(tmp_path / "missing.onnx"))
    app = create_app(f"sqlite:///{tmp_path / 'browser.db'}")
    with TestClient(app, base_url=LOCAL, client=("127.0.0.1", 50000)) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            assert "Piper needs a local .onnx model" in read_event(socket, "error")["message"]
        assert client.get("/api/calls").json() == []


def test_browser_booking_requires_browser_confirmation_after_playback(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    transcripts = ("शिदिए बुक", "সিরিয়াল।", "১", "১", "নমুনা রোগী", "২৫", "হ্যাঁ")
    with demo(tmp_path, transcripts) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            assert "কথোপকথন রেকর্ড" not in read_event(socket, "turn")["reply"]
            assert read_event(socket, "listening")["confirm"] is False
            call = client.get("/api/calls").json()[0]["id"]
            speak(socket)
            read_event(socket, "speech-detected")
            read_event(socket, "transcribing")
            read_event(socket, "recognition-missed")
            assert read_event(socket, "turn")["caller"] == ""
            assert read_event(socket, "listening")["confirm"] is False
            for _ in range(5):
                speak(socket)
                assert read_event(socket, "listening")["confirm"] is False
            socket.send_json({"type": "typed", "text": "০১০০০০০০০০০"})
            # The PCM read-back was sent, but the client has not finished playing it.
            read_event(socket, "playback-end", acknowledge=False)
            socket.send_json({"type": "confirm"})
            assert read_event(socket, "listening")["confirm"] is True
            assert client.post(f"/api/calls/{call}/turn", json={"text": "হ্যাঁ"}).status_code == 404
            socket.send_json({"type": "typed", "text": "হ্যাঁ"})
            speak(socket)
            assert read_event(socket, "listening")["confirm"] is True
            assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
            socket.send_json({"type": "confirm"})
            assert read_event(socket, "end")["reason"] == "complete"
        assert len(client.get("/api/bookings").json()) == 1
        assert [item["status"] for item in client.get("/api/sms").json()] == ["SIMULATED"]
