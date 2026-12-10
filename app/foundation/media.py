"""Authenticated recording access under a private per-tenant storage directory."""
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.foundation.schema_v1 import calls, recordings
from app.foundation.setup import write_audit

SAFE_COMPONENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
AUDIO_TYPES = {"audio/wav", "audio/ogg", "audio/mpeg", "audio/flac"}


def media_routes(db, identity, root):
    router = APIRouter(prefix="/api")

    @router.get("/calls/{call_id}/recordings")
    def recording_list(call_id: str, access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            known = c.scalar(select(calls.c.id).where(
                calls.c.hospital_id == access.tenant, calls.c.id == call_id,
            ))
            if known is None:
                raise HTTPException(404, "Call not found")
            fields = (recordings.c.id, recordings.c.track, recordings.c.content_type, recordings.c.duration_ms)
            return [dict(row) for row in c.execute(select(*fields).where(
                recordings.c.hospital_id == access.tenant, recordings.c.call_id == call_id,
            )).mappings()]

    @router.get("/calls/{call_id}/recordings/{item}")
    def recording(call_id: str, item: str, access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            row = c.execute(select(recordings).where(
                recordings.c.hospital_id == access.tenant, recordings.c.call_id == call_id,
                recordings.c.id == item,
            )).mappings().one_or_none()
            if row is None or not SAFE_COMPONENT.fullmatch(access.tenant) or not SAFE_COMPONENT.fullmatch(row["storage_key"]):
                raise HTTPException(404, "Recording not found")
            tenant_root = root / access.tenant
            path = tenant_root / row["storage_key"]
            if tenant_root.is_symlink() or path.is_symlink() or not path.is_file() or row["content_type"] not in AUDIO_TYPES:
                raise HTTPException(404, "Recording not found")
            write_audit(c, access, "read", recordings, item)
        return FileResponse(path, media_type=row["content_type"], headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        })

    return router
