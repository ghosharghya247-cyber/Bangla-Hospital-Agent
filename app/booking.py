"""Domain functions: use only inside a transaction; never let an LLM call SQL."""
import time
from uuid import uuid4
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select, update, and_, func
from app.db import sessions, doctors, holds, patients, bookings, sms

class BookingError(Exception): pass

def available(c, tenant, doctor):
    today = datetime.now(ZoneInfo('Asia/Dhaka')).date().isoformat()
    return c.execute(select(sessions).where(sessions.c.hospital_id==tenant, sessions.c.doctor_id==doctor, sessions.c.date>today, sessions.c.next_serial<=sessions.c.capacity).order_by(sessions.c.date)).mappings().all()

def reserve(c, tenant, call, session, name, age, phone, ttl=180):
    # The session row is locked on PostgreSQL; SQLite has BEGIN IMMEDIATE.
    row=c.execute(select(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==session).with_for_update()).mappings().one_or_none()
    if not row or row['date']<=datetime.now(ZoneInfo('Asia/Dhaka')).date().isoformat() or row['next_serial']>row['capacity']:
        raise BookingError('No availability')
    serial=row['next_serial']; hid=str(uuid4())
    c.execute(update(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==session).values(next_serial=serial+1))
    c.execute(holds.insert().values(id=hid,hospital_id=tenant,session_id=session,call_id=call,serial=serial,name=name,age=age,phone=phone,expires_at=int(time.time())+ttl,state='held'))
    return dict(id=hid,serial=serial,date=row['date'],arrival=row['arrival'])

def cancel(c, tenant, call, hid):
    c.execute(update(holds).where(holds.c.hospital_id==tenant,holds.c.call_id==call,holds.c.id==hid,holds.c.state=='held').values(state='cancelled'))

def confirm(c, tenant, call, hid, *, explicitly_confirmed):
    if explicitly_confirmed is not True: raise BookingError('Explicit confirmation required')
    h=c.execute(select(holds).where(holds.c.hospital_id==tenant,holds.c.call_id==call,holds.c.id==hid).with_for_update()).mappings().one_or_none()
    if not h: raise BookingError('Hold not found')
    old=c.execute(select(bookings).where(bookings.c.hospital_id==tenant,bookings.c.call_id==call)).mappings().one_or_none()
    if h['state']=='confirmed' and old: return dict(old)
    if h['state']!='held' or h['expires_at']<=int(time.time()): raise BookingError('Hold expired or unavailable')
    # No disclosure based on caller ID; reuse only exact already-provided details.
    p=c.execute(select(patients.c.id).where(patients.c.hospital_id==tenant,patients.c.phone==h['phone'],patients.c.name==h['name'],patients.c.age==h['age'])).first()
    pid=p[0] if p else str(uuid4())
    if not p: c.execute(patients.insert().values(hospital_id=tenant,id=pid,name=h['name'],age=h['age'],phone=h['phone']))
    b=dict(id=str(uuid4()),hospital_id=tenant,session_id=h['session_id'],call_id=call,patient_id=pid,serial=h['serial'],status='Booked')
    c.execute(bookings.insert().values(**b))
    c.execute(update(holds).where(holds.c.id==hid).values(state='confirmed'))
    s=c.execute(select(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==h['session_id'])).mappings().one()
    d=c.execute(select(doctors).where(doctors.c.hospital_id==tenant,doctors.c.id==s['doctor_id'])).mappings().one()
    msg=f"ডেমো: {h['name']}, {d['name']}, {s['date']}, সকাল {s['arrival']}, সিরিয়াল {h['serial']}। এটি পরীক্ষামূলক বুকিং।"
    # Transactional mock outbox; no network or real SMS.
    c.execute(sms.insert().values(id=str(uuid4()),hospital_id=tenant,booking_id=b['id'],recipient=h['phone'],text=msg,status='SIMULATED'))
    return b
