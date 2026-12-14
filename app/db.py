"""Local prototype persistence. Not a substitute for tenant authorization/RLS."""
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from sqlalchemy import (create_engine, MetaData, Table, Column, String, Integer,
                        Boolean, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Text, select)
from sqlalchemy.engine import make_url

metadata = MetaData()
hospitals = Table('hospitals', metadata, Column('id', String, primary_key=True), Column('name', String, nullable=False), Column('greeting', Text, nullable=False), Column('emergency', Text, nullable=False))
doctors = Table('doctors', metadata, Column('hospital_id', String, primary_key=True), Column('id', String, primary_key=True), Column('name', String, nullable=False), Column('department', String, nullable=False), Column('fee', Integer, nullable=False))
sessions = Table('sessions', metadata, Column('hospital_id', String, primary_key=True), Column('id', String, primary_key=True), Column('doctor_id', String, nullable=False), Column('date', String, nullable=False), Column('arrival', String, nullable=False), Column('capacity', Integer, nullable=False), Column('next_serial', Integer, nullable=False, default=1), ForeignKeyConstraint(['hospital_id','doctor_id'], ['doctors.hospital_id','doctors.id']), CheckConstraint('capacity > 0'))
patients = Table('patients', metadata, Column('hospital_id', String, primary_key=True), Column('id', String, primary_key=True), Column('name', String, nullable=False), Column('age', Integer, nullable=False), Column('phone', String, nullable=False))
calls = Table('calls', metadata, Column('hospital_id', String, primary_key=True), Column('id', String, primary_key=True), Column('outcome', String, nullable=False), Column('stage', String, nullable=False), Column('context', Text, nullable=False), Column('created_at', Integer, nullable=False), Column('handled', Boolean, nullable=False, default=False), Column('reason', String))
turns = Table('turns', metadata, Column('id', String, primary_key=True), Column('hospital_id', String, nullable=False), Column('call_id', String, nullable=False), Column('seq', Integer, nullable=False), Column('speaker', String, nullable=False), Column('text', Text, nullable=False), Column('at', Integer, nullable=False), ForeignKeyConstraint(['hospital_id','call_id'], ['calls.hospital_id','calls.id']), UniqueConstraint('hospital_id','call_id','seq'))
holds = Table('holds', metadata, Column('id', String, primary_key=True), Column('hospital_id', String, nullable=False), Column('session_id', String, nullable=False), Column('call_id', String, nullable=False), Column('serial', Integer, nullable=False), Column('name', String, nullable=False), Column('age', Integer, nullable=False), Column('phone', String, nullable=False), Column('expires_at', Integer, nullable=False), Column('state', String, nullable=False), ForeignKeyConstraint(['hospital_id','session_id'], ['sessions.hospital_id','sessions.id']), ForeignKeyConstraint(['hospital_id','call_id'], ['calls.hospital_id','calls.id']), UniqueConstraint('hospital_id','session_id','serial'))
bookings = Table('bookings', metadata, Column('id', String, primary_key=True), Column('hospital_id', String, nullable=False), Column('session_id', String, nullable=False), Column('call_id', String, nullable=False), Column('patient_id', String, nullable=False), Column('serial', Integer, nullable=False), Column('status', String, nullable=False), ForeignKeyConstraint(['hospital_id','session_id'], ['sessions.hospital_id','sessions.id']), ForeignKeyConstraint(['hospital_id','call_id'], ['calls.hospital_id','calls.id']), ForeignKeyConstraint(['hospital_id','patient_id'], ['patients.hospital_id','patients.id']), UniqueConstraint('hospital_id','session_id','serial'), UniqueConstraint('hospital_id','call_id'))
sms = Table('sms', metadata, Column('id', String, primary_key=True), Column('hospital_id', String, nullable=False), Column('booking_id', String, nullable=False), Column('recipient', String, nullable=False), Column('text', Text, nullable=False), Column('status', String, nullable=False), ForeignKeyConstraint(['booking_id'], ['bookings.id']), UniqueConstraint('booking_id'))

def refresh_demo_sessions(c, tenant, today):
    """Extend only the SQLite starter fixtures, inside the caller's write transaction."""
    if c.dialect.name != 'sqlite' or tenant not in {'demo-a', 'demo-b'}:
        return
    dates = [(today + timedelta(days=offset)).isoformat() for offset in (1, 2)]
    for doctor_id in ('d1', 'd2'):
        scope = (sessions.c.hospital_id == tenant, sessions.c.doctor_id == doctor_id)
        # The original demo rows are the schedule template. Historical appointments
        # and holds must continue to reference their original dates and serials.
        template = c.execute(select(sessions.c.arrival, sessions.c.capacity).where(
            *scope, sessions.c.id == f'{doctor_id}-1',
        )).one_or_none()
        if template is None:
            continue
        scheduled = set(c.scalars(select(sessions.c.date).where(*scope, sessions.c.date.in_(dates))))
        for day in dates:
            if day not in scheduled:
                c.execute(sessions.insert().values(
                    hospital_id=tenant, id=f'{doctor_id}-{day}', doctor_id=doctor_id,
                    date=day, arrival=template.arrival, capacity=template.capacity, next_serial=1,
                ))


class Database:
    def __init__(self, url):
        parsed = make_url(url)
        if parsed.get_backend_name() == 'sqlite':
            if parsed.database and parsed.database != ':memory:':
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
            self.engine = create_engine(url, connect_args={'timeout': 30})
            from sqlalchemy import event
            @event.listens_for(self.engine, 'connect')
            def configure(conn, _):
                conn.execute('PRAGMA foreign_keys=ON')
        else:
            self.engine = create_engine(url, pool_pre_ping=True)
    def init(self):
        metadata.create_all(self.engine)
    @contextmanager
    def write(self):
        with self.engine.connect() as c:
            try:
                if c.dialect.name == 'sqlite':
                    c.exec_driver_sql('BEGIN IMMEDIATE')
                else:
                    c.begin()
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise
    def transaction(self, _tenant):
        return self.write()

    def seed(self):
        today = datetime.now(ZoneInfo('Asia/Dhaka')).date()
        with self.write() as c:
            for tenant, title in [('demo-a','ডেমো হাসপাতাল A'), ('demo-b','ডেমো হাসপাতাল B')]:
                if c.execute(select(hospitals.c.id).where(hospitals.c.id==tenant)).first():
                    refresh_demo_sessions(c, tenant, today)
                    continue
                c.execute(hospitals.insert().values(id=tenant, name=title, greeting=f'স্বাগতম। এটি {title} এর পরীক্ষামূলক AI সহকারী। শুধু কাল্পনিক তথ্য দিন।', emergency='জরুরি হলে নিকটস্থ জরুরি বিভাগে যান।'))
                for did, name, dept, fee in [('d1','ডা. নমুনা রহমান','মেডিসিন',500),('d2','ডা. নমুনা দাস','চক্ষু',700)]:
                    c.execute(doctors.insert().values(hospital_id=tenant,id=did,name=name,department=dept,fee=fee))
                    for offset in (1,2):
                        date=(today+timedelta(days=offset)).isoformat()
                        c.execute(sessions.insert().values(hospital_id=tenant,id=f'{did}-{offset}',doctor_id=did,date=date,arrival='10:00',capacity=10,next_serial=1))
