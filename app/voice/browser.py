"""Loopback-only microphone endpoint for the legacy synthetic website."""
import asyncio
from collections import deque
from importlib.util import find_spec
from ipaddress import ip_address
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from app import db as legacy
from app.providers.local import OllamaIntent, ProviderUnavailable
from app.voice.domain import VoiceDialogue
from app.voice.media import BROWSER_RATE, FRAME_MS
from app.voice.providers import Espeak, Piper, Whisper
from app.voice.session import CallSession

ASSETS = Path(__file__).resolve().parents[1] / "static"
BROWSER_FRAME_BYTES = BROWSER_RATE * FRAME_MS // 1000 * 2


def local_origin(socket):
    try:
        origin = urlsplit(socket.headers.get("origin", ""))
        peer = ip_address(socket.client.host) if socket.client else None
        loopback_name = origin.hostname == "localhost" or ip_address(origin.hostname).is_loopback
    except ValueError:
        return False
    return bool(
        peer and peer.is_loopback and loopback_name and origin.scheme in {"http", "https"}
        and origin.netloc == socket.headers.get("host") and not origin.path
        and not origin.query and not origin.fragment and origin.username is None
    )


class BrowserPeer:
    def __init__(self, socket):
        self.socket = socket
        self.pending = deque(maxlen=16)
        self.marker = 0
        self.awaiting = None
        self.played = asyncio.Event()

    def notify(self, kind, **data):
        self.pending.append({"type": kind, **data})

    async def send(self, pcm):
        async with asyncio.timeout(1):
            if pcm:
                self.pending.append(pcm)
            while self.pending:
                message = self.pending.popleft()
                if isinstance(message, bytes):
                    await self.socket.send_bytes(message)
                else:
                    await self.socket.send_json(message)

    async def wait_playback(self, duration):
        self.marker += 1
        self.awaiting = self.marker
        self.played.clear()
        self.notify("playback-end", marker=self.marker)
        try:
            await asyncio.wait_for(self.played.wait(), duration + 3)
        finally:
            self.awaiting = None

    async def receive(self):
        while True:
            message = await self.socket.receive()
            if message["type"] == "websocket.disconnect":
                return "disconnect", b""
            frame = message.get("bytes")
            if frame is not None:
                if len(frame) != BROWSER_FRAME_BYTES:
                    raise ValueError("Invalid microphone frame")
                return "pcm", frame
            text = message.get("text", "")
            if len(text) > 1024:
                raise ValueError("Invalid browser voice command")
            event = json.loads(text)
            if event == {"type": "stop"}:
                return "disconnect", b""
            if event == {"type": "confirm"}:
                return "booking-key", "1"
            if event == {"type": "cancel"}:
                return "booking-key", "2"
            if isinstance(event, dict) and event.keys() == {"type", "text"} and event["type"] == "typed":
                value = event["text"]
                if isinstance(value, str) and 1 <= len(value.strip()) <= 120:
                    return "typed", value.strip()
                raise ValueError("Invalid typed turn")
            if self.awaiting is not None and isinstance(event, dict) and event.get("type") == "played":
                if type(event.get("marker")) is int and event == {"type": "played", "marker": self.awaiting}:
                    self.played.set()
                continue
            if isinstance(event, dict) and event.get("type") == "played":
                continue
            raise ValueError("Invalid browser voice command")


def install_browser_voice(app, db, settings, *, enabled, dialogue_providers, providers=None):
    live = False
    piper_model = os.getenv("BROWSER_PIPER_MODEL")
    resolver = dialogue_providers.doctor_resolver

    def local_providers():
        synthesis = (Piper(Path(piper_model), rate=BROWSER_RATE) if piper_model else
                     Espeak(settings, rate=BROWSER_RATE, words_per_minute=140))
        return Whisper(settings, rate=BROWSER_RATE), synthesis

    @app.get("/voice/status", include_in_schema=False)
    def status():
        websocket_ready = providers is not None or any(find_spec(name) for name in ("websockets", "wsproto"))
        result = {"enabled": enabled, "websocket_ready": websocket_ready,
                  "doctor_selection": "ollama" if resolver is not None else "rules"}
        if enabled and isinstance(resolver, OllamaIntent):
            try:
                resolver.model_info(timeout=2)
                available = True
            except ProviderUnavailable:
                available = False
            result["ollama"] = {"url": settings.ollama_url, "model": settings.ollama_model, "model_available": available}
        return result

    @app.get("/voice/ui.js", include_in_schema=False)
    def ui():
        return FileResponse(ASSETS / "voice-ui.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})

    @app.get("/voice/capture.js", include_in_schema=False)
    def capture():
        return FileResponse(ASSETS / "voice-capture.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-store"})

    @app.websocket("/voice/live")
    async def browser_call(socket: WebSocket):
        nonlocal live
        if not enabled or not local_origin(socket):
            await socket.close(code=1008)
            return
        if live:
            await socket.close(code=1013, reason="Another voice conversation is active")
            return
        live = True
        try:
            await socket.accept()
            try:
                speech, synthesis = providers if providers is not None else await asyncio.to_thread(local_providers)
            except ProviderUnavailable as exc:
                await socket.send_json({"type": "error", "message": str(exc)})
                return
            classifier = dialogue_providers.classifier if resolver is not None else None
            domain = VoiceDialogue(db, "demo-a", None, classifier=classifier, doctor_resolver=resolver, storage=legacy)
            peer = BrowserPeer(socket)
            session = CallSession(
                str(uuid4()), peer, domain, speech, synthesis, None, observer=peer,
                idle_seconds=None, max_seconds=None,
                rate=BROWSER_RATE, quiet_ms=600,
            )
            reason = await session.run()
            if reason != "disconnect":
                await socket.send_json({"type": "end", "reason": reason, "booked": session.outcome == "BOOKED"})
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            live = False
            try:
                await socket.close()
            except (RuntimeError, WebSocketDisconnect, OSError):
                pass
