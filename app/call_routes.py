"""Call and booking routes shared by the two local profiles."""
import base64
import binascii
import json
import wave
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from app.audio import InvalidAudio, validate_pcm16
from app.dialogue import start, step
from app.intent import safety_reason
from app.providers.local import ProviderTimeout, ProviderUnavailable

DHAKA = ZoneInfo("Asia/Dhaka")
class Turn(BaseModel): text: str = Field(min_length=1,max_length=500)
class Audio(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio_base64: str = Field(min_length=1, max_length=2_800_000)

class LegacyWav(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wav_base64: str = Field(min_length=1, max_length=2_800_000)

def call_routes(db, providers, storage, identity, *, bridge=False, secured=False):
    app = APIRouter(prefix="/api/bridge" if bridge else "/api")
    calls, turns, bookings, sms = storage.calls, storage.turns, storage.bookings, storage.sms

    def scope(access, cid):
        filters = [calls.c.hospital_id == access.tenant, calls.c.id == cid]
        if bridge:
            filters.append(calls.c.line_id == access.line_id)
        return filters

    def call_view(row):
        result = dict(row)
        if secured:
            result["created_dhaka"] = datetime.fromtimestamp(row.created_at, DHAKA).strftime("%d/%m/%Y %H:%M")
        return result

    @app.post('/calls')
    def new_call(access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            return start(c, access.tenant, storage=storage, line_id=access.line_id)
    def call_stage(access, cid):
        with db.transaction(access.tenant) as c:
            row = c.execute(select(calls.c.stage, calls.c.context).where(*scope(access, cid))).one_or_none()
        if row is None or json.loads(row.context).get("browser_voice"):
            raise HTTPException(404, "Call not available to this simulator")
        return row.stage
    def process(access, cid, text, *, from_audio=False):
        stage = call_stage(access, cid)
        intent = 'unknown'
        if stage == 'intent' and text.strip() and safety_reason(text) is None:
            try:
                intent = providers.classifier.classify(text)
            except ProviderUnavailable:
                pass
        with db.transaction(access.tenant) as c:
            return step(c, access.tenant, cid, text, intent, from_audio=from_audio, storage=storage)
    @app.post('/calls/{cid}/turn')
    def turn(cid: str, body: Turn, access=Depends(identity)):
        # A gateway string is treated as a transcript. The simulator's typed confirmation guard still applies.
        return process(access, cid, body.text, from_audio=bridge)
    @app.post('/calls/{cid}/audio')
    def audio(cid:str,body:Audio | LegacyWav,access=Depends(identity)):
        if providers.stt is None: raise HTTPException(503,'Enable local Whisper first; use text otherwise')
        call_stage(access, cid)
        try:
            encoded = body.audio_base64 if isinstance(body, Audio) else body.wav_base64
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(400, 'Upload a valid audio file') from None
        if isinstance(body, LegacyWav):
            try:
                validate_pcm16(data)
            except (ValueError, wave.Error, EOFError):
                raise HTTPException(400, 'Use PCM16 WAV up to 30 seconds') from None
        try:
            text = providers.stt.transcribe(data)
        except InvalidAudio as exc:
            raise HTTPException(400, str(exc)) from None
        except ProviderTimeout:
            raise HTTPException(504, 'Local STT timed out; use text or retry') from None
        except ProviderUnavailable:
            raise HTTPException(503, 'Local STT unavailable; inspect local setup') from None
        if len(text) > 500:
            raise HTTPException(422, 'Transcription exceeds the turn limit')
        result = process(access, cid, text, from_audio=True)
        result['recognized'] = text
        if providers.tts is not None:
            try: result['wav_base64']=base64.b64encode(providers.tts.synthesize(result['reply'])).decode()
            except ProviderUnavailable: result['tts_error']='Local TTS failed; reply available as text'
        return result
    if bridge:
        return app

    @app.get('/calls')
    def history(access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            return [call_view(r) for r in c.execute(select(calls.c.id,calls.c.outcome,calls.c.created_at,calls.c.handled,calls.c.reason).where(calls.c.hospital_id==access.tenant).order_by(calls.c.created_at.desc()).limit(100)).mappings()]
    @app.get('/calls/{cid}')
    def detail(cid: str, access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            fields = [calls.c.id, calls.c.outcome, calls.c.created_at, calls.c.handled, calls.c.reason]
            turn_fields = [turns.c.speaker, turns.c.text, turns.c.at]
            if secured:
                fields.extend((calls.c.duration_seconds, calls.c.summary))
                turn_fields.append(turns.c.offset_ms)
            row = c.execute(select(*fields).where(*scope(access, cid))).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Call not found")
            transcript = c.execute(select(*turn_fields).where(
                turns.c.hospital_id == access.tenant, turns.c.call_id == cid,
            ).order_by(turns.c.seq)).mappings()
            return {"call": call_view(row), "transcript": [dict(turn) for turn in transcript]}
    @app.post('/calls/{cid}/handled')
    def handled(cid:str,access=Depends(identity)):
        with db.transaction(access.tenant) as c:
            values = {"handled": True}
            if secured:
                values.update(handled_by=access.user_id, handled_at=datetime.now(UTC))
            if not c.execute(update(calls).where(*scope(access, cid), calls.c.outcome == "ESCALATED").values(**values)).rowcount: raise HTTPException(404,'Escalation not found')
        return {'handled':True}
    @app.get('/bookings')
    def list_bookings(access=Depends(identity)):
        with db.transaction(access.tenant) as c: return [dict(r) for r in c.execute(select(bookings).where(bookings.c.hospital_id==access.tenant).limit(100)).mappings()]
    @app.get('/sms')
    def list_sms(access=Depends(identity)):
        with db.transaction(access.tenant) as c: return [dict(r) for r in c.execute(select(sms).where(sms.c.hospital_id==access.tenant).limit(100)).mappings()]
    return app
