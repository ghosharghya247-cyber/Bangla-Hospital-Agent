"""Domain functions: use only inside a transaction; never let an LLM call SQL."""
import time
from uuid import uuid4
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select, update
from app import db as legacy

class BookingError(Exception): pass

def available(c, tenant, doctor, *, storage=legacy):
    sessions = storage.sessions
    today = datetime.now(ZoneInfo('Asia/Dhaka')).date()
    if storage is legacy:
        legacy.refresh_demo_sessions(c, tenant, today)
    eligible = select(sessions).where(
        sessions.c.hospital_id == tenant, sessions.c.doctor_id == doctor,
        sessions.c.date > today.isoformat(), sessions.c.next_serial <= sessions.c.capacity,
    )
    if storage is not legacy:
        eligible = eligible.where(~select(storage.leaves.c.id).where(
            storage.leaves.c.hospital_id == tenant, storage.leaves.c.doctor_id == doctor,
            storage.leaves.c.day == sessions.c.date,
        ).exists())
    return c.execute(eligible.order_by(sessions.c.date, sessions.c.arrival)).mappings().all()

def reserve(c, tenant, call, session, name, age, phone, ttl=180, *, storage=legacy):
    sessions, holds = storage.sessions, storage.holds
    # The session row is locked on PostgreSQL; SQLite has BEGIN IMMEDIATE.
    row=c.execute(select(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==session).with_for_update()).mappings().one_or_none()
    if not row or row['date']<=datetime.now(ZoneInfo('Asia/Dhaka')).date().isoformat() or row['next_serial']>row['capacity']:
        raise BookingError('No availability')
    if storage is not legacy:
        if not c.scalar(select(storage.doctors.c.active).where(
            storage.doctors.c.hospital_id == tenant, storage.doctors.c.id == row["doctor_id"]
        )) or not any(slot["id"] == session for slot in available(c, tenant, row["doctor_id"], storage=storage)):
            raise BookingError("No availability")
    serial=row['next_serial']; hid=str(uuid4())
    c.execute(update(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==session).values(next_serial=serial+1))
    c.execute(holds.insert().values(id=hid,hospital_id=tenant,session_id=session,call_id=call,serial=serial,name=name,age=age,phone=phone,expires_at=int(time.time())+ttl,state='held'))
    return dict(id=hid,serial=serial,date=row['date'],arrival=row['arrival'])

def cancel(c, tenant, call, hid, *, storage=legacy):
    holds = storage.holds
    c.execute(update(holds).where(holds.c.hospital_id==tenant,holds.c.call_id==call,holds.c.id==hid,holds.c.state=='held').values(state='cancelled'))

def confirm(c, tenant, call, hid, *, explicitly_confirmed, storage=legacy):
    holds, bookings, patients = storage.holds, storage.bookings, storage.patients
    sessions, doctors, sms = storage.sessions, storage.doctors, storage.sms
    if explicitly_confirmed is not True: raise BookingError('Explicit confirmation required')
    h=c.execute(select(holds).where(holds.c.hospital_id==tenant,holds.c.call_id==call,holds.c.id==hid).with_for_update()).mappings().one_or_none()
    if not h: raise BookingError('Hold not found')
    old=c.execute(select(bookings).where(bookings.c.hospital_id==tenant,bookings.c.call_id==call)).mappings().one_or_none()
    if h['state']=='confirmed' and old: return dict(old)
    if h['state']!='held' or h['expires_at']<=int(time.time()): raise BookingError('Hold expired or unavailable')
    # No disclosure based on caller ID; reuse only exact already-provided details.
    if storage is not legacy:
        hospital = storage.hospitals
        code = c.scalar(select(hospital.c.next_patient_code).where(hospital.c.id == tenant).with_for_update())
    # A browser call has no caller ID. Never merge patients on a missing phone.
    p = None
    if h['phone']:
        p=c.execute(select(patients.c.id).where(patients.c.hospital_id==tenant,patients.c.phone==h['phone'],patients.c.name==h['name'],patients.c.age==h['age'])).first()
    pid=p[0] if p else str(uuid4())
    if not p:
        values = dict(hospital_id=tenant, id=pid, name=h["name"], age=h["age"], phone=h["phone"])
        if storage is not legacy:
            if code > 999999:
                raise BookingError("Patient codes exhausted")
            values["patient_code"] = f"RH-{code:06d}"
            c.execute(update(hospital).where(hospital.c.id == tenant).values(next_patient_code=code + 1))
        c.execute(patients.insert().values(**values))
    if storage is not legacy:
        c.execute(update(storage.calls).where(
            storage.calls.c.hospital_id == tenant, storage.calls.c.id == call,
        ).values(patient_id=pid))
    b=dict(id=str(uuid4()),hospital_id=tenant,session_id=h['session_id'],call_id=call,patient_id=pid,serial=h['serial'],status='Booked')
    c.execute(bookings.insert().values(**b))
    c.execute(update(holds).where(holds.c.hospital_id==tenant, holds.c.id==hid).values(state='confirmed'))
    s=c.execute(select(sessions).where(sessions.c.hospital_id==tenant,sessions.c.id==h['session_id'])).mappings().one()
    d=c.execute(select(doctors).where(doctors.c.hospital_id==tenant,doctors.c.id==s['doctor_id'])).mappings().one()
    msg=f"ডেমো: {h['name']}, {d['name']}, {s['date']}, সকাল {s['arrival']}, সিরিয়াল {h['serial']}। এটি পরীক্ষামূলক বুকিং।"
    # Transactional mock outbox; no network or real SMS.
    c.execute(sms.insert().values(id=str(uuid4()),hospital_id=tenant,booking_id=b['id'],recipient=h['phone'],text=msg,status='SIMULATED'))
    return b
