"""Opt-in synthetic SIP worker. Run on the Asterisk host with a provisioned test line."""
import argparse
import asyncio
import logging
import os
from pathlib import Path

from sqlalchemy.engine import make_url

from app.foundation.database import FoundationDatabase
from app.providers.config import LocalSettings
from app.providers.local import LocalProviders
from app.voice.audiosocket import Listener
from app.voice.domain import VoiceDialogue
from app.voice.providers import Espeak, Whisper
from app.voice.session import CallSession


async def serve(args):
    settings = LocalSettings.from_env()
    if settings.stt_backend != "whisper" or settings.tts_backend != "espeak":
        raise SystemExit("Set STT_BACKEND=whisper and TTS_BACKEND=espeak for the local SIP worker")
    url = make_url(os.environ["DATABASE_URL"]).update_query_dict({
        "connect_timeout": "3", "options": "-c statement_timeout=3000 -c lock_timeout=1500",
    })
    db = FoundationDatabase(url)
    db.verify_runtime_role()
    speech, synthesis = Whisper(settings), Espeak(settings)
    if settings.intent_backend == "ollama":
        classifier = LocalProviders.from_settings(settings).classifier
    else:
        classifier = None
    domain = VoiceDialogue(db, args.tenant, args.line, classifier=classifier)
    root = Path(os.getenv("PRIVATE_RECORDINGS_DIR", ".local/recordings")).resolve()
    completion_dir = Path(os.getenv("BHA_COMPLETION_DIR", ".local/voice-completed")).resolve()
    completion_dir.mkdir(parents=True, exist_ok=True, mode=0o750)
    listener = Listener(lambda cid, peer: CallSession(cid, peer, domain, speech, synthesis, root),
                        args.max_calls, completion_dir)
    server = await asyncio.start_server(listener.serve, "127.0.0.1", args.port, limit=8192, backlog=8)
    logging.info("Synthetic AudioSocket listening on loopback port %d", args.port)
    try:
        async with server:
            await server.serve_forever()
    finally:
        for task in list(listener.tasks):
            task.cancel()
        if listener.tasks:
            await asyncio.gather(*listener.tasks, return_exceptions=True)
        db.engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", choices=("demo-a", "demo-b"), required=True)
    parser.add_argument("--line", choices=("line-demo-a", "line-demo-b"), required=True)
    parser.add_argument("--port", type=int, default=9019)
    parser.add_argument("--max-calls", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    if args.line != f"line-{args.tenant}" or not 1024 <= args.port <= 65535:
        parser.error("Choose a matching seeded tenant and test line, and an unprivileged port")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
