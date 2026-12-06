import json, time
from datetime import date
from uuid import uuid4
from sqlalchemy import select, update, func
from app.bangla import normalize_date, normalize_number, normalize_phone, recognize_confirmation
from app.db import hospitals, doctors, calls, turns, sessions
from app.booking import available, reserve, confirm, cancel, BookingError
from app.intent import Intent, safety_reason

def display_date(iso_date):
    return date.fromisoformat(iso_date).strftime('%d/%m/%Y')

def log(c,tenant,cid,speaker,text):
    seq=c.execute(select(func.max(turns.c.seq)).where(turns.c.hospital_id==tenant,turns.c.call_id==cid)).scalar() or 0
    c.execute(turns.insert().values(id=str(uuid4()),hospital_id=tenant,call_id=cid,seq=seq+1,speaker=speaker,text=text,at=int(time.time())))

def start(c,tenant):
    h=c.execute(select(hospitals).where(hospitals.c.id==tenant)).mappings().one()
    cid=str(uuid4()); greeting=h['greeting']+' সিরিয়াল বুক করতে বা ডাক্তার সম্পর্কে জানতে বলুন।'
    c.execute(calls.insert().values(hospital_id=tenant,id=cid,outcome='OPEN',stage='intent',context='{}',created_at=int(time.time()),handled=False))
    log(c,tenant,cid,'agent',greeting)
    return dict(call_id=cid,reply=greeting,stage='intent',outcome='OPEN')

def step(c,tenant,cid,text,intent: Intent='unknown', *, from_audio=False):
    row=c.execute(select(calls).where(calls.c.hospital_id==tenant,calls.c.id==cid).with_for_update()).mappings().one_or_none()
    if not row: raise LookupError('Call not found')
    if row['stage']=='done': return dict(call_id=cid,reply='কলটি শেষ হয়েছে।',stage='done',outcome=row['outcome'])
    ctx=json.loads(row['context']); stage=row['stage']; outcome='OPEN'; reason=None
    log(c,tenant,cid,'caller',text); reply=''
    ds=c.execute(select(doctors).where(doctors.c.hospital_id==tenant).order_by(doctors.c.id)).mappings().all()
    def doclist(): return '। '.join(f"{i}. {d['name']} ({d['department']}) ফি {d['fee']} টাকা" for i,d in enumerate(ds,1))
    def escalate(why):
        nonlocal stage,outcome,reason,reply
        if ctx.get('hold'): cancel(c,tenant,cid,ctx['hold'])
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
        if intent=='book': stage='doctor';reply='ডাক্তার নির্বাচন করুন (নম্বর লিখুন): '+doclist()
        elif intent=='info': stage='done';outcome='COMPLETE';reply=doclist()+'। ধন্যবাদ।'
        elif intent=='escalate': escalate('request')
        else: bad('আমি বুঝতে পারিনি। সিরিয়াল বা ডাক্তার সম্পর্কে বলুন।')
    elif stage=='doctor':
        number = normalize_number(text)
        if number is not None and 1<=number<=len(ds):
            d=ds[number-1];slots=available(c,tenant,d['id'])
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
        if 2<=len(text.strip())<=100: ctx.update(name=text.strip(),fail=0);stage='age';reply='রোগীর বয়স কত? (সংখ্যা)'
        else: bad('নাম আবার বলুন।')
    elif stage=='age':
        age = normalize_number(text)
        if age is not None and 0<=age<=120: ctx.update(age=age,fail=0);stage='phone';reply='ডেমো ফোন নম্বর দিন (১১ সংখ্যা)। বাস্তব নম্বর দেবেন না।'
        else: bad('০ থেকে ১২০ পর্যন্ত বয়স দিন।')
    elif stage=='phone':
        phone = normalize_phone(text)
        if phone:
            try:
                h=reserve(c,tenant,cid,ctx['session'],ctx['name'],ctx['age'],phone)
                d=next(d for d in ds if d['id']==ctx['doctor']);ctx.update(hold=h['id'],fail=0);stage='confirm';reply=f"{ctx['name']}, বয়স {ctx['age']}, ফোন {phone}, {d['name']}, {display_date(h['date'])} {h['arrival']}, ফি {d['fee']} টাকা, প্রস্তাবিত সিরিয়াল {h['serial']}। নিশ্চিত হলে 'হ্যাঁ', বাতিল হলে 'না' লিখুন।"
            except BookingError: escalate('slot unavailable')
        else: bad('১১ সংখ্যার ডেমো নম্বর দিন।')
    elif stage=='confirm':
        decision = recognize_confirmation(text)
        if decision == 'yes' and from_audio:
            reply = "বুকিং নিশ্চিত করতে 'হ্যাঁ' লিখুন।"
        elif decision == 'yes':
            try:
                b=confirm(c,tenant,cid,ctx['hold'],explicitly_confirmed=True);stage='done';outcome='BOOKED';reply=f"ডেমো বুকিং নিশ্চিত। আপনার সিরিয়াল {b['serial']}। পরীক্ষামূলক SMS লগে যোগ হয়েছে। ধন্যবাদ।"
            except BookingError: escalate('hold expired')
        elif decision == 'no':
            cancel(c,tenant,cid,ctx['hold']);stage='done';outcome='COMPLETE';reply='বুকিং বাতিল হয়েছে। ধন্যবাদ।'
        else: bad('নিশ্চিত হলে হ্যাঁ, বাতিল হলে না লিখুন।')
    else: escalate('unexpected state')
    if stage=='done': ctx={} # retain transcript, not redundant dialogue state
    c.execute(update(calls).where(calls.c.hospital_id==tenant,calls.c.id==cid).values(stage=stage,context=json.dumps(ctx,ensure_ascii=False),outcome=outcome,reason=reason))
    log(c,tenant,cid,'agent',reply)
    return dict(call_id=cid,reply=reply,stage=stage,outcome=outcome)
