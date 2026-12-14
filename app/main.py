"""Single-tenant SQLite simulator. The secured API uses the app.phase02:create_app factory."""
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

from app import db as legacy
from app.call_routes import call_routes
from app.providers.config import LocalSettings
from app.providers.local import LocalProviders
from app.voice.browser import install_browser_voice


@dataclass(frozen=True)
class DemoAccess:
    tenant: str = "demo-a"
    line_id: None = None


def create_app(url=None, *, providers: LocalProviders | None = None, isolated_test_tenants=False,
               browser_voice_providers=None):
    db = legacy.Database(url or os.getenv("DATABASE_URL", "sqlite:///./.local/demo.db"))
    if db.engine.dialect.name != "sqlite" and not isolated_test_tenants:
        raise RuntimeError("The mock simulator requires SQLite. Use app.phase02:create_app --factory for PostgreSQL.")

    @asynccontextmanager
    async def lifespan(_app):
        db.init()
        db.seed()
        try:
            yield
        finally:
            db.engine.dispose()

    def single_demo():
        return DemoAccess()

    def fixture_tenant(x_demo_tenant: str = Header("demo-a")):
        if x_demo_tenant not in {"demo-a", "demo-b"}:
            raise HTTPException(404, "Unknown demo tenant")
        return DemoAccess(x_demo_tenant)

    app = FastAPI(title="Bangla Hospital Agent — synthetic demo", lifespan=lifespan)
    app.state.db = db
    settings = LocalSettings.from_env()
    providers = providers if providers is not None else LocalProviders.from_settings(settings)
    app.include_router(call_routes(db, providers, legacy, fixture_tenant if isolated_test_tenants else single_demo))

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).parent / "static/index.html", headers={"Cache-Control": "no-store"})

    @app.get("/health")
    def health():
        return {"status": "ok", "profile": "local-demo"}

    if db.engine.dialect.name == "sqlite":
        install_browser_voice(app, db, settings, enabled=os.getenv("BROWSER_VOICE") == "1",
                              providers=browser_voice_providers, dialogue_providers=providers)

    return app


app = create_app()
