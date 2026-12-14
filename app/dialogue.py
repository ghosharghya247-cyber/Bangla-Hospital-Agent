import json, time
import unicodedata
from datetime import UTC, date, datetime
from uuid import uuid4
from sqlalchemy import select, update, func
from app.bangla import (
    normalize_date, normalize_menu_number, normalize_number, normalize_phone, recognize_confirmation,
    spoken_appointment, spoken_number,
)
from app import db as legacy
from app.booking import available, reserve, confirm, cancel, BookingError
from app.doctor_selection import doctor_options, list_doctors, voice_doctor
from app.intent import Intent, safety_reason
from app.foundation.facts import configured_reply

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
    elif voice:
        greeting = greeting.replace('AI', 'এআই')
    context = json.dumps({"browser_voice": True}) if voice and not record_audio else "{}"
    values = dict(hospital_id=tenant, id=cid, outcome="OPEN", stage="intent", context=context,
                  created_at=int(time.time()), handled=False)
    if storage is not legacy:
        values["line_id"] = line_id
    c.execute(calls.insert().values(**values))
    log(c,tenant,cid,'agent',greeting,storage=storage,offset_ms=0 if voice else None)
    return dict(call_id=cid,reply=greeting,stage='intent',outcome='OPEN')

def step(c,tenant,cid,text,intent: Intent='unknown', *, from_audio=False, storage=legacy,
         offset_ms=None, caller_offset_ms=None, voice=False, doctor_hint=None):
    calls, sessions = storage.calls, storage.sessions
    row=c.execute(select(calls).where(calls.c.hospital_id==tenant,calls.c.id==cid).with_for_update()).mappings().one_or_none()
    if not row: raise LookupError('Call not found')
    if row['stage']=='done': return dict(call_id=cid,reply='কলটি শেষ হয়েছে।',stage='done',outcome=row['outcome'])
    ctx=json.loads(row['context']); stage=row['stage']; outcome='OPEN'; reason=None
    browser = ctx.get('browser_voice', False)
    if browser and not voice:
        raise LookupError('Use the browser voice session for this call')
    log(c,tenant,cid,'caller',text,storage=storage,
        offset_ms=caller_offset_ms if caller_offset_ms is not None else offset_ms); reply=''
    ds = list_doctors(c, tenant, storage)
    menu_offered = stage == 'doctor' or (browser and bool(ctx.get('doctor_choices')))
    def select_doctor():
        options = doctor_options(ds, ctx.get('doctor_choices', [d['id'] for d in ds]))
        if voice:
            selected = voice_doctor(text, options, allow_number=menu_offered)
            if selected is None and doctor_hint is not None:
                number, doctor_id = doctor_hint
                option = options.get(number)
                if option is not None and option['id'] == doctor_id:
                    return option
            return selected
        return options.get(normalize_number(text))
    def doctor_name(doctor):
        return doctor['name'].replace('ডা. ', 'ডাক্তার ', 1)
    def doclist():
        if browser:
            return '। '.join(f"নম্বর {spoken_number(i)}, {doctor_name(d)}, {d['department']} বিভাগ। ফি {spoken_number(d['fee'])} টাকা"
                            for i, d in enumerate(ds, 1))
        return '। '.join(f"{i}. {d['name']} ({d['department']}) ফি {d['fee']} টাকা" for i,d in enumerate(ds,1))
    def offer_slots(doctor):
        nonlocal stage, reply
        slots = available(c, tenant, doctor['id'], storage=storage)
        if not slots:
            if browser:
                alternatives = [d for d in ds if d['id'] != doctor['id']
                                and available(c, tenant, d['id'], storage=storage)]
                reply = f"{doctor_name(doctor)} এর জন্য এখন কোনো খালি সিরিয়াল নেই।"
                if alternatives:
                    ctx.update(doctor_choices=[d['id'] for d in ds], fail=0)
                    stage = 'doctor'
                    names = ' অথবা '.join(doctor_name(d) for d in alternatives)
                    reply += f" {names} এর সিরিয়াল পাওয়া যাচ্ছে। চাইলে ডাক্তারের নাম বলুন।"
                else:
                    stage = 'intent'
                    ctx.pop('doctor_choices', None)
                    reply += ' আপাতত অন্য কোনো সিরিয়ালও খালি নেই। আর কিছু জানতে চান?'
                return
            escalate('no availability')
            return
        ctx.update(doctor=doctor['id'], slots=[r['id'] for r in slots], fail=0)
        stage = 'slot'
        if browser:
            options = '। '.join(f"নম্বর {spoken_number(i)}, {spoken_appointment(r['date'], r['arrival'])}"
                               for i, r in enumerate(slots, 1))
            reply = (f"{doctor_name(doctor)}। ফি {spoken_number(doctor['fee'])} টাকা। "
                     f"তালিকার নম্বর বা তারিখ বলুন। {options}।")
        else:
            reply = 'তারিখ নির্বাচন করুন: ' + '। '.join(
                f"{i}. {display_date(r['date'])} {r['arrival']}, ফি {doctor['fee']} টাকা" for i, r in enumerate(slots, 1)
            )
    def escalate(why):
        nonlocal stage,outcome,reason,reply
        if ctx.get('hold'): cancel(c,tenant,cid,ctx['hold'],storage=storage)
        stage='done';outcome='ESCALATED';reason=why;reply='এই অনুরোধ কর্মীদের জন্য নথিভুক্ত করা হয়েছে। এটি ডেমো, প্রকৃত কলব্যাক হবে না।'
    def bad(message):
        nonlocal reply
        ctx['fail']=ctx.get('fail',0)+1
        if ctx['fail']>=2: escalate('uncertain')
        else: reply=message
    def prepare_review(phone):
        nonlocal stage, reply
        try:
            d = next((doctor for doctor in ds if doctor["id"] == ctx["doctor"]), None)
            if d is None:
                raise BookingError("Doctor unavailable")
            h=reserve(c,tenant,cid,ctx['session'],ctx['name'],ctx['age'],phone,storage=storage)
            ctx.update(hold=h['id'],fail=0);stage='confirm'
            if browser:
                reply = (f"রোগীর নাম {ctx['name']}। বয়স {spoken_number(ctx['age'])} বছর। "
                         f"{doctor_name(d)}। আসবেন {spoken_appointment(h['date'], h['arrival'])}। "
                         f"ফি {spoken_number(d['fee'])} টাকা। প্রস্তাবিত সিরিয়াল {spoken_number(h['serial'])}। "
                         "সব ঠিক থাকলে পর্দায় বুকিং নিশ্চিত করার বোতামটি চাপুন।")
            else:
                reply=f"{ctx['name']}, বয়স {ctx['age']}, ফোন {phone}, {d['name']}, {display_date(h['date'])} {h['arrival']}, ফি {d['fee']} টাকা, প্রস্তাবিত সিরিয়াল {h['serial']}।"
                reply += (' নিশ্চিত করতে এক চাপুন, বাতিল করতে দুই চাপুন।' if voice
                          else " নিশ্চিত হলে 'হ্যাঁ', বাতিল হলে 'না' লিখুন।")
        except BookingError: escalate('slot unavailable')
    # Rules are deliberately narrow and not a validated medical safety classifier.
    reason_hint = safety_reason(text)
    if reason_hint == 'emergency':
        escalate('emergency'); reply='আমি চিকিৎসা পরামর্শ দিতে পারি না। জরুরি হলে এখনই নিকটস্থ জরুরি বিভাগে যান।'
    elif reason_hint == 'medical advice':
        escalate('medical advice');reply='আমি রোগ নির্ণয় বা চিকিৎসা পরামর্শ দিতে পারি না। চিকিৎসকের সঙ্গে যোগাযোগ করুন।'
    elif reason_hint: escalate(reason_hint)
    elif stage=='intent':
        fact = configured_reply(c, tenant, text) if storage is not legacy else None
        doctor = select_doctor() if voice and intent != 'escalate' and (menu_offered or intent == 'book') else None
        if fact is not None:
            stage='done';outcome='COMPLETE';reply=fact
        elif doctor is not None:
            offer_slots(doctor)
        elif intent=='book' and ds:
            ctx['doctor_choices'] = [d['id'] for d in ds]
            stage = 'doctor'
            if browser:
                ctx['fail'] = 0
                reply = 'কোন ডাক্তারকে দেখাতে চান? পুরো নাম বা তালিকার নম্বর বলুন। ' + doclist() + '।'
            else:
                prompt = ('ডাক্তার নির্বাচন করুন। নাম বা নম্বর বলুন, অথবা নম্বর চাপুন: ' if voice else
                          'ডাক্তার নির্বাচন করুন (নম্বর লিখুন): ')
                reply = prompt + doclist()
        elif intent=='book': escalate('no availability')
        elif intent=='info' and browser and ds:
            ctx['fail'] = 0
            ctx['doctor_choices'] = [d['id'] for d in ds]
            reply = doclist() + '। সিরিয়াল নিতে ডাক্তারের নাম বা তালিকার নম্বর বলুন।'
        elif intent=='info': stage='done';outcome='COMPLETE';reply=doclist()+'। ধন্যবাদ।'
        elif intent=='escalate': escalate('request')
        elif menu_offered: bad('ডাক্তারের পুরো নাম বা তালিকার একটি নম্বর বলুন।')
        else: bad('আমি বুঝতে পারিনি। সিরিয়াল বা ডাক্তার সম্পর্কে বলুন।')
    elif stage=='doctor':
        doctor = select_doctor()
        if doctor is not None:
            offer_slots(doctor)
        else:
            bad('ডাক্তারের পুরো নাম বা তালিকার একটি নম্বর বলুন।' if voice else 'তালিকার ডাক্তার নম্বর দিন।')
    elif stage=='slot':
        number = normalize_menu_number(text) if voice else normalize_number(text)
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
        if 2<=len(name)<=100:
            ctx.update(name=name,fail=0);stage='age';reply='রোগীর বয়স কত বছর?' if browser else 'রোগীর বয়স কত? (সংখ্যা)'
        else: bad('নাম আবার বলুন।')
    elif stage=='age':
        age = normalize_number(text)
        if age is not None and 0<=age<=120:
            ctx.update(age=age, fail=0)
            if browser:
                prepare_review("")
            else:
                stage = 'phone'
                reply = 'ডেমো ফোন নম্বর দিন (১১ সংখ্যা)। বাস্তব নম্বর দেবেন না।'
        else: bad('০ থেকে ১২০ পর্যন্ত বয়স দিন।')
    elif stage=='phone':
        phone = normalize_phone(text)
        if phone:
            prepare_review(phone)
        else: bad('১১ সংখ্যার ডেমো নম্বর দিন।')
    elif stage=='confirm':
        decision = recognize_confirmation(text)
        if browser and from_audio:
            reply = 'বুকিং নিশ্চিত বা বাতিল করতে পর্দার বোতাম ব্যবহার করুন।'
        elif decision == 'yes' and from_audio:
            reply = "নিশ্চিত করতে এক চাপুন, বাতিল করতে দুই চাপুন।" if voice else "বুকিং নিশ্চিত করতে 'হ্যাঁ' লিখুন।"
        elif decision == 'yes':
            try:
                b=confirm(c,tenant,cid,ctx['hold'],explicitly_confirmed=True,storage=storage);stage='done';outcome='BOOKED';reply=f"ডেমো বুকিং নিশ্চিত। আপনার সিরিয়াল {b['serial']}। পরীক্ষামূলক SMS লগে যোগ হয়েছে। ধন্যবাদ।"
                if browser:
                    reply = f"আপনার ডেমো বুকিং নিশ্চিত হয়েছে। আপনার সিরিয়াল {spoken_number(b['serial'])}। ধন্যবাদ। বিদায়।"
            except BookingError:
                if browser:
                    cancel(c, tenant, cid, ctx.pop('hold'), storage=storage)
                    doctor = next((d for d in ds if d['id'] == ctx['doctor']), None)
                    if doctor is not None:
                        offer_slots(doctor)
                        reply = 'আগের সিরিয়ালটি ধরে রাখার সময় শেষ হয়েছে। ' + reply
                    else:
                        escalate('no availability')
                else:
                    escalate('hold expired')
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
