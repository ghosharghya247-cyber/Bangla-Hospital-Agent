"""Loopback-only synthetic demo. Tenant selection is NOT authentication."""
import os, base64, binascii, wave
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from app.db import Database, calls, turns, bookings, sms
from app.dialogue import start, step
from app.audio import InvalidAudio, validate_pcm16
from app.intent import safety_reason
from app.providers.config import LocalSettings
from app.providers.local import LocalProviders, ProviderTimeout, ProviderUnavailable

class Turn(BaseModel): text: str = Field(min_length=1,max_length=500)
class Audio(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio_base64: str = Field(min_length=1, max_length=2_800_000)

class LegacyWav(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wav_base64: str = Field(min_length=1, max_length=2_800_000)

def tenant(x_demo_tenant: str=Header('demo-a')):
    if x_demo_tenant not in {'demo-a','demo-b'}: raise HTTPException(404,'Unknown demo tenant')
    return x_demo_tenant

def create_app(url=None, *, providers: LocalProviders | None = None):
    db=Database(url or os.getenv('DATABASE_URL','sqlite:///./.local/demo.db'))
    @asynccontextmanager
    async def lifespan(app):
        db.init();db.seed();yield;db.engine.dispose()
    app=FastAPI(title='Bangla Hospital Agent — synthetic demo',lifespan=lifespan)
    app.state.db=db
    providers = providers if providers is not None else LocalProviders.from_settings(LocalSettings.from_env())
    @app.get('/')
    def home():
        return FileResponse(
            Path(__file__).parent / 'static/index.html',
            headers={'Cache-Control': 'no-store'},
        )
    @app.get('/health')
    def health(): return {'status':'ok','profile':'local-demo'}
    @app.post('/api/calls')
    def new_call(t=Depends(tenant)):
        with db.write() as c: return start(c,t)
    def call_stage(t, cid):
        with db.engine.connect() as c:
            stage=c.execute(select(calls.c.stage).where(calls.c.hospital_id==t,calls.c.id==cid)).scalar_one_or_none()
        if stage is None: raise HTTPException(404,'Call not found')
        return stage
    def process(t, cid, text, *, from_audio=False):
        stage = call_stage(t, cid)
        intent = 'unknown'
        if stage == 'intent' and text.strip() and safety_reason(text) is None:
            try:
                intent = providers.classifier.classify(text)
            except ProviderUnavailable:
                pass
        with db.write() as c:
            return step(c, t, cid, text, intent, from_audio=from_audio)
    @app.post('/api/calls/{cid}/turn')
    def turn(cid:str,body:Turn,t=Depends(tenant)): return process(t,cid,body.text)
    @app.post('/api/calls/{cid}/audio')
    def audio(cid:str,body:Audio | LegacyWav,t=Depends(tenant)):
        if providers.stt is None: raise HTTPException(503,'Enable local Whisper first; use text otherwise')
        call_stage(t, cid)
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
        result = process(t, cid, text, from_audio=True)
        result['recognized'] = text
        if providers.tts is not None:
            try: result['wav_base64']=base64.b64encode(providers.tts.synthesize(result['reply'])).decode()
            except ProviderUnavailable: result['tts_error']='Local TTS failed; reply available as text'
        return result
    @app.get('/api/calls')
    def history(t=Depends(tenant)):
        with db.engine.connect() as c:
            return [dict(r) for r in c.execute(select(calls.c.id,calls.c.outcome,calls.c.created_at,calls.c.handled,calls.c.reason).where(calls.c.hospital_id==t).order_by(calls.c.created_at.desc()).limit(100)).mappings()]
    @app.get('/api/calls/{cid}')
    def detail(cid:str,t=Depends(tenant)):
        with db.engine.connect() as c:
            row=c.execute(select(calls.c.id,calls.c.outcome,calls.c.handled,calls.c.reason).where(calls.c.hospital_id==t,calls.c.id==cid)).mappings().one_or_none()
            if not row: raise HTTPException(404,'Call not found')
            return dict(call=dict(row),transcript=[dict(r) for r in c.execute(select(turns.c.speaker,turns.c.text,turns.c.at).where(turns.c.hospital_id==t,turns.c.call_id==cid).order_by(turns.c.seq)).mappings()])
    @app.post('/api/calls/{cid}/handled')
    def handled(cid:str,t=Depends(tenant)):
        with db.write() as c:
            if not c.execute(update(calls).where(calls.c.hospital_id==t,calls.c.id==cid,calls.c.outcome=='ESCALATED').values(handled=True)).rowcount: raise HTTPException(404,'Escalation not found')
        return {'handled':True}
    @app.get('/api/bookings')
    def list_bookings(t=Depends(tenant)):
        with db.engine.connect() as c: return [dict(r) for r in c.execute(select(bookings).where(bookings.c.hospital_id==t).limit(100)).mappings()]
    @app.get('/api/sms')
    def list_sms(t=Depends(tenant)):
        with db.engine.connect() as c: return [dict(r) for r in c.execute(select(sms).where(sms.c.hospital_id==t).limit(100)).mappings()]
    return app
app=create_app()
