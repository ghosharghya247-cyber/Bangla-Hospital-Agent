import json
from datetime import datetime, timedelta
from threading import Event
import time
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select, update
from starlette.websockets import WebSocketDisconnect

from app.db import holds, sessions
from app.main import create_app
from app.providers.local import LocalProviders, ProviderTimeout
from app.voice.media import SILENCE
from scripts.voice_lab import ScriptedSTT, TONE, TestTone

LOCAL = "http://127.0.0.1:8000"


def demo(tmp_path, transcripts=(), *, providers=None):
    return TestClient(
        create_app(f"sqlite:///{tmp_path / 'browser.db'}", providers=providers,
                   browser_voice_providers=(ScriptedSTT(transcripts), TestTone())),
        base_url=LOCAL,
        client=("127.0.0.1", 50000),
    )


def read_event(socket, target, *, acknowledge=True, forbidden=()):
    for _ in range(80):
        event = socket.receive()
        if "bytes" in event:
            assert event["bytes"] == TONE * 3
        if "text" not in event:
            continue
        data = json.loads(event["text"])
        assert data["type"] not in forbidden
        if data["type"] == "playback-end" and acknowledge:
            socket.send_json({"type": "played", "marker": data["marker"]})
        if data["type"] == target:
            return data
    raise AssertionError(f"Did not receive {target}")


def speak(socket):
    for frame in (TONE * 2,) * 8 + (SILENCE * 2,) * 31:
        socket.send_bytes(frame)


@pytest.mark.parametrize("restart", [True, False])
def test_expired_demo_schedule_recovers_and_books_by_name(monkeypatch, tmp_path, restart):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    today = datetime.now(ZoneInfo("Asia/Dhaka")).date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    previous = (today - timedelta(days=2)).isoformat()
    turns = ("ডাক্তার সম্পর্কে জানতে চাই", "নমুনা রহমান", "এক", "নমুনা রোগী", "২৫")
    with demo(tmp_path, turns) as client:
        db = client.app.state.db
        scope = (sessions.c.hospital_id == "demo-a", sessions.c.doctor_id == "d1")
        with db.write() as connection:
            connection.execute(update(sessions).where(*scope).values(date=previous, next_serial=4))
        if restart:
            db.seed()
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            for index, text in enumerate(turns):
                speak(socket)
                event = read_event(socket, "turn")
                assert event["caller"] == text
                if index == 1:
                    assert "ডাক্তার নমুনা রহমান" in event["reply"]
                    assert "তারিখ বলুন" in event["reply"]
                listening = read_event(socket, "listening")
            assert listening["confirm"]
            assert client.get("/api/bookings").json() == []
            socket.send_json({"type": "confirm"})
            assert read_event(socket, "end")["booked"]
        db.seed()
        with db.transaction("demo-a") as connection:
            rows = connection.execute(select(sessions).where(*scope)).mappings().all()
        assert len(rows) == 4
        assert [(r["date"], r["next_serial"]) for r in rows if r["date"] == previous] == [(previous, 4)] * 2
        booked, = client.get("/api/bookings").json()
        selected, = [r for r in rows if r["id"] == booked["session_id"]]
        assert selected["date"] == tomorrow and selected["next_serial"] == 2
        assert [sms["recipient"] for sms in client.get("/api/sms").json()] == [""]


def test_full_doctor_offers_another_without_resetting_capacity(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    with demo(tmp_path, ("সিরিয়াল", "নমুনা রহমান", "নমুনা দাস")) as client:
        with client.app.state.db.write() as connection:
            connection.execute(update(sessions).where(
                sessions.c.hospital_id == "demo-a", sessions.c.doctor_id == "d1",
            ).values(next_serial=sessions.c.capacity + 1))
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            for expected in ("কোন ডাক্তারকে", "খালি সিরিয়াল নেই", "ডাক্তার নমুনা দাস। ফি"):
                speak(socket)
                assert expected in read_event(socket, "turn")["reply"]
                read_event(socket, "listening")
        assert client.get("/api/bookings").json() == []


def test_browser_voice_rejects_disabled_and_cross_origin_connections(monkeypatch, tmp_path):
    monkeypatch.delenv("BROWSER_VOICE", raising=False)
    with demo(tmp_path) as client:
        assert client.get("/voice/status").json()["enabled"] is False
        assert client.get("/voice/status").json()["doctor_selection"] == "rules"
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
            socket.send_json({"type": "typed", "text": "ডাক্তারের ফি কত"})
            assert "পাঁচশো টাকা" in read_event(socket, "turn")["reply"]
            read_event(socket, "listening")
            time.sleep(12.2)  # A browser pause longer than the former silence deadline is not a turn.
            speak(socket)
            read_event(socket, "speech-detected")
            read_event(socket, "transcribing")
            read_event(socket, "recognition-missed")
            assert read_event(socket, "turn")["caller"] == ""
            assert read_event(socket, "listening")["confirm"] is False
            for _ in range(4):
                speak(socket)
                assert read_event(socket, "listening")["confirm"] is False
            speak(socket)
            readback = read_event(socket, "turn")["reply"]
            assert "সকাল দশটা" in readback
            assert "ফোন" not in readback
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
            assert "বুকিং নিশ্চিত হয়েছে" in read_event(socket, "turn")["reply"]
            closing = read_event(socket, "playback-end", acknowledge=False)
            assert len(client.get("/api/bookings").json()) == 1
            socket.send_json({"type": "played", "marker": closing["marker"]})
            assert read_event(socket, "end", forbidden=("listening",)) == {
                "type": "end", "reason": "complete", "booked": True,
            }
        assert len(client.get("/api/bookings").json()) == 1
        assert [item["status"] for item in client.get("/api/sms").json()] == ["SIMULATED"]


@pytest.mark.parametrize("booking_turns", [
    ("আমি ডাক্তার নমুনা রহমান এর সিরিয়াল নিতে চাই",),
    ("নমুনা রহমান",),
    ("তালিকার নম্বর হল এক",),
    ("সিরিয়াল নিতে চাই", "তালিকার নম্বর হল এক"),
    ("সিরিয়াল নিতে চাই", "নমুনা রহমান এক"),
    ("সিরিয়াল নিতে চাই", "নমুনা রহমান"),
])
def test_browser_selects_spoken_doctor_and_confirms(monkeypatch, tmp_path, booking_turns):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    transcripts = (
        "আমি একজন হাতে ব্যথার ডাক্তার দেখাতে চাই",
        *booking_turns, "তালিকার নম্বর হল এক", "নমুনা রোগী", "২৫",
    )
    with demo(tmp_path, transcripts) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            replies = []
            for expected in transcripts:
                speak(socket)
                turn = read_event(socket, "turn")
                assert turn["caller"] == expected
                replies.append(turn["reply"])
                listening = read_event(socket, "listening")
            assert "তালিকার নম্বর বা তারিখ বলুন" in replies[len(booking_turns)]
            assert "কাল্পনিক রোগীর নাম বলুন" in replies[len(booking_turns) + 1]
            assert "ডাক্তার নমুনা রহমান" in replies[-1]
            assert listening["confirm"] is True
            assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
            socket.send_json({"type": "confirm"})
            assert read_event(socket, "end")["booked"] is True
        assert [booking["session_id"] for booking in client.get("/api/bookings").json()] == ["d1-1"]
        assert [sms["status"] for sms in client.get("/api/sms").json()] == ["SIMULATED"]


@pytest.mark.parametrize("unclear", ["নমুনা রহমান দুই", "এক অথবা দুই", "নমুনা রহমান নয়"])
def test_browser_asks_again_for_unclear_doctor(monkeypatch, tmp_path, unclear):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    monkeypatch.setenv("INTENT_BACKEND", "ollama")

    def choose(_self, text, _choices, *, menu_offered):
        assert not menu_offered and text == "সিরিয়াল নিতে চাই"
        return None

    monkeypatch.setattr("app.providers.local.OllamaIntent.choose_doctor", choose)
    with demo(tmp_path, ("সিরিয়াল নিতে চাই", unclear, "২ নম্বর")) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            speak(socket)
            read_event(socket, "listening")
            speak(socket)
            assert "পুরো নাম বা তালিকার একটি নম্বর" in read_event(socket, "turn")["reply"]
            read_event(socket, "listening")
            speak(socket)
            assert "সাতশো টাকা" in read_event(socket, "turn")["reply"]
            assert read_event(socket, "listening")["confirm"] is False


@pytest.mark.parametrize("request_turns", [
    ("ডাক্তার নমুনা দাশের একটা সিরিয়াল করে দেন",),
    ("সিরিয়াল নিতে চাই", "আপনি দ্বিতীয় যে ডাক্তার বললেন উনার কাছে যাব"),
])
def test_browser_routes_final_stt_through_ollama_to_booking(monkeypatch, tmp_path, request_turns):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    monkeypatch.setenv("INTENT_BACKEND", "ollama")
    transcripts = (*request_turns, "১", "নমুনা রোগী", "২৫", "হ্যাঁ")
    original_client = httpx.Client
    calls = []

    def ollama(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        assert body["think"] is False and "tools" not in body
        assert body["format"]["properties"]["choice"]["enum"] == [0, 1, 2]
        prompt = body["messages"][-1]["content"]
        assert "বিকল্প: ১ নমুনা রহমান, ২ নমুনা দাস।" in prompt
        text = json.loads(prompt.split("ট্রান্সক্রিপ্ট: ", 1)[1])
        calls.append((text, prompt.startswith("তালিকা বলা হয়েছে: True।")))
        choice = 2 if text == request_turns[-1] else 0
        return httpx.Response(200, json={"message": {"content": json.dumps({"choice": choice})}})

    monkeypatch.setattr("app.providers.local.httpx.Client", lambda **options:
                        original_client(**options, transport=httpx.MockTransport(ollama)))
    with demo(tmp_path, transcripts) as client:
        status = client.get("/voice/status").json()
        assert status["doctor_selection"] == "ollama"
        assert status["ollama"]["model_available"] is True
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            for index, expected in enumerate(transcripts):
                speak(socket)
                turn = read_event(socket, "turn")
                assert turn["caller"] == expected
                if index == len(request_turns) - 1:
                    assert "ডাক্তার নমুনা দাস" in turn["reply"]
                listening = read_event(socket, "listening")
            assert listening["confirm"] is True
            assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
            socket.send_json({"type": "confirm"})
            assert read_event(socket, "end")["booked"] is True
        assert [booking["session_id"] for booking in client.get("/api/bookings").json()] == ["d2-1"]
        assert [sms["status"] for sms in client.get("/api/sms").json()] == ["SIMULATED"]
    assert calls == [(text, index > 0) for index, text in enumerate(request_turns)]


def test_browser_status_reports_missing_model(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    monkeypatch.setenv("INTENT_BACKEND", "ollama")
    original_client = httpx.Client

    def empty_inventory(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": []})

    monkeypatch.setattr("app.providers.local.httpx.Client", lambda **options:
                        original_client(**options, transport=httpx.MockTransport(empty_inventory)))
    with demo(tmp_path) as client:
        assert client.get("/voice/status").json()["ollama"] == {
            "url": "http://127.0.0.1:11434", "model": "qwen3:4b", "model_available": False,
        }


def test_browser_ignores_an_ollama_choice_after_interruption(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    choosing = Event()
    release = Event()

    class SlowDoctorResolver:
        def choose_doctor(self, text, choices, *, menu_offered):
            if not menu_offered:
                return None
            choosing.set()
            assert release.wait(4)
            return 2

    providers = LocalProviders(doctor_resolver=SlowDoctorResolver())
    with demo(tmp_path, ("সিরিয়াল", "যিনি প্রথমে বললেন উনার কাছে", "এক"), providers=providers) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            speak(socket)
            read_event(socket, "listening")
            speak(socket)
            read_event(socket, "transcribing")
            try:
                assert choosing.wait(3)
                speak(socket)
                read_event(socket, "speech-detected")
            finally:
                release.set()
            reply = read_event(socket, "turn")
            assert reply["caller"] == "এক"
            assert "ডাক্তার নমুনা রহমান" in reply["reply"]


def test_browser_keeps_booking_open_if_ollama_times_out(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")

    class UnavailableDoctorResolver:
        def choose_doctor(self, text, choices, *, menu_offered):
            raise ProviderTimeout("test deadline")

    providers = LocalProviders(doctor_resolver=UnavailableDoctorResolver())
    transcripts = ("সিরিয়াল চাই", "দ্বিতীয় যে ডাক্তার বললেন", "দুই")
    with demo(tmp_path, transcripts, providers=providers) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            for expected in ("কোন ডাক্তারকে দেখাতে চান", "পুরো নাম বা তালিকার একটি নম্বর", "ডাক্তার নমুনা দাস"):
                speak(socket)
                assert expected in read_event(socket, "turn")["reply"]
                read_event(socket, "listening")
            assert client.get("/api/bookings").json() == []


def test_expired_browser_readback_offers_another_slot(monkeypatch, tmp_path):
    monkeypatch.setenv("BROWSER_VOICE", "1")
    with demo(tmp_path, ("না",)) as client:
        with client.websocket_connect("ws://127.0.0.1:8000/voice/live", headers={"Origin": LOCAL}) as socket:
            read_event(socket, "listening")
            for value in ("সিরিয়াল", "১", "১", "নমুনা রোগী", "২৫"):
                socket.send_json({"type": "typed", "text": value})
                listening = read_event(socket, "listening")
            assert listening["confirm"] is True
            speak(socket)
            assert read_event(socket, "listening")["confirm"] is True
            with client.app.state.db.transaction("demo-a") as connection:
                connection.execute(update(holds).where(holds.c.hospital_id == "demo-a").values(expires_at=0))
            socket.send_json({"type": "confirm"})
            assert "সময় শেষ হয়েছে" in read_event(socket, "turn")["reply"]
            assert read_event(socket, "listening")["confirm"] is False
            assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
            for value in ("২", "নমুনা রোগী", "২৫"):
                socket.send_json({"type": "typed", "text": value})
                listening = read_event(socket, "listening")
            assert listening["confirm"] is True
            socket.send_json({"type": "cancel"})
            assert "বাতিল হয়েছে" in read_event(socket, "turn")["reply"]
            assert read_event(socket, "end")["booked"] is False
        assert client.get("/api/bookings").json() == client.get("/api/sms").json() == []
