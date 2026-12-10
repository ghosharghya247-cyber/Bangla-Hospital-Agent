import json, time
import unicodedata
from datetime import UTC, date, datetime
from uuid import uuid4
from sqlalchemy import select, update, func
from app.bangla import normalize_date, normalize_number, normalize_phone, recognize_confirmation
from app import db as legacy
from app.booking import available, reserve, confirm, cancel, BookingError
from app.intent import Intent, safety_reason
from app.foundation.facts import configured_reply, phrase

def display_date(iso_date):
    return date.fromisoformat(iso_date).strftime('%d/%m/%Y')

def log(c,tenant,cid,speaker,text, *, storage=legacy, offset_ms=None):
    turns = storage.turns
    seq=c.execute(select(func.max(turns.c.seq)).where(turns.c.hospital_id==tenant,turns.c.call_id==cid)).scalar() or 0
    values = dict(id=str(uuid4()), hospital_id=tenant, call_id=cid, seq=seq + 1,
                  speaker=speaker, text=text, at=int(time.time()))
    if offset_ms is not None and storage is not legacy:
        values["offset_ms"] = offset_ms
    c.execute(turns.insert().values(**values))

def start(c,tenant, *, storage=legacy, line_id=None, call_id=None, voice=False, record_audio=True):
    hospitals, calls = storage.hospitals, storage.calls
    h=c.execute(select(hospitals).where(hospitals.c.id==tenant)).mappings().one()
    cid = call_id or str(uuid4())
    greeting = h['greeting'] + ' সিরিয়াল বুক করতে বা ডাক্তার সম্পর্কে জানতে বলুন।'
    if voice and record_audio:
        greeting = 'এটি পরীক্ষামূলক এআই কল। কথোপকথন রেকর্ড করা হবে। শুধু কাল্পনিক তথ্য দিন। ' + greeting
    context = json.dumps({"browser_voice": True}) if voice and not record_audio else "{}"
    values = dict(hospital_id=tenant, id=cid, outcome="OPEN", stage="intent", context=context,
                  created_at=int(time.time()), handled=False)
    if storage is not legacy:
        values["line_id"] = line_id
    c.execute(calls.insert().values(**values))
    log(c,tenant,cid,'agent',greeting,storage=storage,offset_ms=0 if voice else None)
    return dict(call_id=cid,reply=greeting,stage='intent',outcome='OPEN')

def step(c,tenant,cid,text,intent: Intent='unknown', *, from_audio=False, storage=legacy,
         offset_ms=None, caller_offset_ms=None, voice=False):
    calls, doctors, sessions = storage.calls, storage.doctors, storage.sessions
    row=c.execute(select(calls).where(calls.c.hospital_id==tenant,calls.c.id==cid).with_for_update()).mappings().one_or_none()
    if not row: raise LookupError('Call not found')
    if row['stage']=='done': return dict(call_id=cid,reply='কলটি শেষ হয়েছে।',stage='done',outcome=row['outcome'])
    ctx=json.loads(row['context']); stage=row['stage']; outcome='OPEN'; reason=None
    if ctx.get('browser_voice') and not voice:
        raise LookupError('Use the browser voice session for this call')
    log(c,tenant,cid,'caller',text,storage=storage,
        offset_ms=caller_offset_ms if caller_offset_ms is not None else offset_ms); reply=''
    listing = select(doctors)
    if storage is not legacy:
        dept = storage.departments
        listing = listing.join(dept, (dept.c.hospital_id == doctors.c.hospital_id)
                                & (dept.c.id == doctors.c.department_id)).add_columns(
            dept.c.name_bn.label("department")
        ).where(doctors.c.active.is_(True))
    ds = c.execute(listing.where(doctors.c.hospital_id == tenant).order_by(doctors.c.id)).mappings().all()
    def doclist(): return '। '.join(f"{i}. {d['name']} ({d['department']}) ফি {d['fee']} টাকা" for i,d in enumerate(ds,1))
    def escalate(why):
        nonlocal stage,outcome,reason,reply
        if ctx.get('hold'): cancel(c,tenant,cid,ctx['hold'],storage=storage)
        stage='done';outcome='ESCALATED';reason=why;reply='এই অনুরোধ কর্মীদের জন্য নথিভুক্ত করা হয়েছে। এটি ডেমো, প্রকৃত কলব্যাক হবে না।'
    def bad(message):
        nonlocal reply
        ctx['fail']=ctx.get('fail',0)+1
        if ctx['fail']>=2: escalate('uncertain')
        else: reply=message
    # Rules are deliberately narrow and not a validated medical safety classifier.
    reason_hint = safety_reason(text)
    if reason_hint == 'emergency':
        escalate('emergency'); reply='আমি চিকিৎসা পরামর্শ দিতে পারি না। জরুরি হলে এখনই নিকটস্থ জরুরি বিভাগে যান।'
    elif reason_hint == 'medical advice':
        escalate('medical advice');reply='আমি রোগ নির্ণয় বা চিকিৎসা পরামর্শ দিতে পারি না। চিকিৎসকের সঙ্গে যোগাযোগ করুন।'
    elif reason_hint: escalate(reason_hint)
    elif stage=='intent':
        fact = configured_reply(c, tenant, text) if storage is not legacy else None
        if fact is not None:
            stage='done';outcome='COMPLETE';reply=fact
        elif intent=='book' and ds:
            ctx['doctor_choices'] = [d['id'] for d in ds]
            stage='doctor';reply=('ডাক্তার নির্বাচন করুন। নম্বর বলুন বা চাপুন: ' if voice else
                                  'ডাক্তার নির্বাচন করুন (নম্বর লিখুন): ')+doclist()
        elif intent=='book': escalate('no availability')
        elif intent=='info': stage='done';outcome='COMPLETE';reply=doclist()+'। ধন্যবাদ।'
        elif intent=='escalate': escalate('request')
        else: bad('আমি বুঝতে পারিনি। সিরিয়াল বা ডাক্তার সম্পর্কে বলুন।')
    elif stage=='doctor':
        number = normalize_number(text)
        choices = ctx.get("doctor_choices", [d["id"] for d in ds])
        selected = choices[number - 1] if number is not None and 1 <= number <= len(choices) else None
        if selected is None and voice:
            query = phrase(text)
            matches = [doctor["id"] for doctor in ds if doctor["id"] in choices and
                       query in {phrase(value) for value in (doctor["name"], doctor.get("name_en")) if value}]
            selected = matches[0] if len(matches) == 1 else None
        d = next((doctor for doctor in ds if doctor["id"] == selected), None)
        if d is not None:
            slots=available(c,tenant,d['id'],storage=storage)
            if not slots: escalate('no availability')
            else:
                ctx.update(doctor=d['id'],slots=[r['id'] for r in slots],fail=0);stage='slot';reply='তারিখ নির্বাচন করুন: '+'। '.join(f"{i}. {display_date(r['date'])} {r['arrival']}, ফি {d['fee']} টাকা" for i,r in enumerate(slots,1))
        else: bad('তালিকার ডাক্তার নম্বর দিন।')
    elif stage=='slot':
        number = normalize_number(text)
        selection = None
        if number is not None and 1<=number<=len(ctx['slots']):
            selection = ctx['slots'][number-1]
        elif (day := normalize_date(text)) is not None:
            ids = c.execute(select(sessions.c.id).where(
                sessions.c.hospital_id==tenant, sessions.c.id.in_(ctx['slots']),
                sessions.c.date==day.isoformat(),
            )).scalars().all()
            if len(ids) == 1:
                selection = ids[0]
        if selection:
            ctx.update(session=selection,fail=0);stage='name';reply='কাল্পনিক রোগীর নাম বলুন।'
        else: bad('তালিকার তারিখ নম্বর দিন।')
    elif stage=='name':
        name = ' '.join(unicodedata.normalize('NFC', text).split()) if voice else text.strip()
        if 2<=len(name)<=100: ctx.update(name=name,fail=0);stage='age';reply='রোগীর বয়স কত? (সংখ্যা)'
        else: bad('নাম আবার বলুন।')
    elif stage=='age':
        age = normalize_number(text)
        if age is not None and 0<=age<=120: ctx.update(age=age,fail=0);stage='phone';reply='ডেমো ফোন নম্বর দিন (১১ সংখ্যা)। বাস্তব নম্বর দেবেন না।'
        else: bad('০ থেকে ১২০ পর্যন্ত বয়স দিন।')
    elif stage=='phone':
        phone = normalize_phone(text)
        if phone:
            try:
                d = next((doctor for doctor in ds if doctor["id"] == ctx["doctor"]), None)
                if d is None:
                    raise BookingError("Doctor unavailable")
                h=reserve(c,tenant,cid,ctx['session'],ctx['name'],ctx['age'],phone,storage=storage)
                ctx.update(hold=h['id'],fail=0);stage='confirm'
                reply=f"{ctx['name']}, বয়স {ctx['age']}, ফোন {phone}, {d['name']}, {display_date(h['date'])} {h['arrival']}, ফি {d['fee']} টাকা, প্রস্তাবিত সিরিয়াল {h['serial']}।"
                reply += (' নিশ্চিত করতে এক চাপুন, বাতিল করতে দুই চাপুন।' if voice
                          else " নিশ্চিত হলে 'হ্যাঁ', বাতিল হলে 'না' লিখুন।")
            except BookingError: escalate('slot unavailable')
        else: bad('১১ সংখ্যার ডেমো নম্বর দিন।')
    elif stage=='confirm':
        decision = recognize_confirmation(text)
        if decision == 'yes' and from_audio:
            reply = "নিশ্চিত করতে এক চাপুন, বাতিল করতে দুই চাপুন।" if voice else "বুকিং নিশ্চিত করতে 'হ্যাঁ' লিখুন।"
        elif decision == 'yes':
            try:
                b=confirm(c,tenant,cid,ctx['hold'],explicitly_confirmed=True,storage=storage);stage='done';outcome='BOOKED';reply=f"ডেমো বুকিং নিশ্চিত। আপনার সিরিয়াল {b['serial']}। পরীক্ষামূলক SMS লগে যোগ হয়েছে। ধন্যবাদ।"
            except BookingError: escalate('hold expired')
        elif decision == 'no':
            cancel(c,tenant,cid,ctx['hold'],storage=storage);stage='done';outcome='COMPLETE';reply='বুকিং বাতিল হয়েছে। ধন্যবাদ।'
        else: bad('নিশ্চিত করতে এক চাপুন, বাতিল করতে দুই চাপুন।' if voice else 'নিশ্চিত হলে হ্যাঁ, বাতিল হলে না লিখুন।')
    else: escalate('unexpected state')
    if stage=='done': ctx={} # retain transcript, not redundant dialogue state
    changes = dict(stage=stage, context=json.dumps(ctx, ensure_ascii=False), outcome=outcome, reason=reason)
    if storage is not legacy:
        if row['stage'] == 'intent' and intent != 'unknown':
            changes['intent'] = intent
        if stage == 'done':
            changes.update(ended_utc=datetime.now(UTC), duration_seconds=max(0, int(time.time()) - row['created_at']))
    c.execute(update(calls).where(calls.c.hospital_id==tenant,calls.c.id==cid).values(**changes))
    log(c,tenant,cid,'agent',reply,storage=storage,offset_ms=offset_ms)
    return dict(call_id=cid,reply=reply,stage=stage,outcome=outcome)
