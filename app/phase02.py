"""Secured Phase 02 API. Launch via Uvicorn factory with migrated PostgreSQL."""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.call_routes import call_routes
from app.foundation import schema_v1
from app.foundation.database import FoundationDatabase
from app.foundation.identity import IdentitySettings, StaffIdentity
from app.foundation.media import media_routes
from app.foundation.setup import configuration_routes
from app.providers.config import LocalSettings
from app.providers.local import LocalProviders


def build_api(db, identity, root, *, providers=None, verify_role=True):
    @asynccontextmanager
    async def lifespan(_app):
        try:
            if verify_role:
                db.verify_runtime_role()
            yield
        finally:
            db.engine.dispose()

    app = FastAPI(title="Bangla Hospital Agent — secured local lab", lifespan=lifespan)
    providers = providers if providers is not None else LocalProviders()
    app.include_router(call_routes(db, providers, schema_v1, identity, secured=True))
    app.include_router(call_routes(db, providers, schema_v1, identity.gateway, bridge=True))
    app.include_router(configuration_routes(db, identity))
    app.include_router(media_routes(db, identity, root.resolve()))

    @app.get("/health")
    def health():
        return {"status": "ok", "profile": "phase02-local"}

    return app


def create_app():
    db = FoundationDatabase(os.environ["DATABASE_URL"])
    settings = IdentitySettings(
        issuer=os.getenv("OIDC_ISSUER", "http://127.0.0.1:8081/realms/hospital-demo"),
        jwks_url=os.getenv("OIDC_JWKS_URL", "http://127.0.0.1:8081/realms/hospital-demo/protocol/openid-connect/certs"),
        bridge_lines=json.loads(os.getenv("TRUSTED_LINES_JSON") or "{}"),
    )
    return build_api(
        db, StaffIdentity(db, settings), Path(os.getenv("PRIVATE_RECORDINGS_DIR", ".local/recordings")),
        providers=LocalProviders.from_settings(LocalSettings.from_env()),
    )
