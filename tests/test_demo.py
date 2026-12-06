from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import update
from app.db import holds, sessions

def prepare(c):
    cid=c.post('/api/calls').json()['call_id']
    for text in ['সিরিয়াল','১','১','নমুনা রোগী','২৫','01000000000']:
        r=c.post(f'/api/calls/{cid}/turn',json={'text':text});assert r.status_code==200,r.text
    assert r.json()['stage']=='confirm'
    return cid

def reply(c,cid,text,headers=None): return c.post(f'/api/calls/{cid}/turn',json={'text':text},headers=headers or {})

def test_confirm_once(client):
    cid=prepare(client)
    assert client.get('/api/bookings').json()==[]
    assert client.get('/api/sms').json()==[]
    assert reply(client,cid,'হ্যাঁ').json()['outcome']=='BOOKED'
    reply(client,cid,'হ্যাঁ')
    assert len(client.get('/api/bookings').json())==1
    assert [row['status'] for row in client.get('/api/sms').json()]==['SIMULATED']
    assert len(client.get(f'/api/calls/{cid}').json()['transcript'])==15

def test_cancel(client):
    cid=prepare(client); assert reply(client,cid,'না').json()['outcome']=='COMPLETE'
    assert client.get('/api/bookings').json()==[]

def test_concurrent_serials(client):
    with ThreadPoolExecutor(max_workers=2) as pool: ids=list(pool.map(lambda _:prepare(client),range(2)))
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(lambda cid:reply(client,cid,'হ্যাঁ').json(),ids))
    assert all(r['outcome']=='BOOKED' for r in results)
    assert sorted(b['serial'] for b in client.get('/api/bookings').json())==[1,2]

def test_scope_and_escalation(client):
    cid=prepare(client); h={'X-Demo-Tenant':'demo-b'}
    assert client.get(f'/api/calls/{cid}',headers=h).status_code==404
    assert reply(client,cid,'হ্যাঁ',h).status_code==404
    assert reply(client,cid,'ওষুধ').json()['outcome']=='ESCALATED'
    assert client.get('/api/bookings').json()==[]
    assert client.post(f'/api/calls/{cid}/handled').json()['handled']
    assert client.get('/api/calls').json()[0]['handled'] is True

def test_expired(client):
    cid=prepare(client)
    with client.app.state.db.write() as c:c.execute(update(holds).values(expires_at=0))
    assert reply(client,cid,'হ্যাঁ').json()['outcome']=='ESCALATED'
    assert client.get('/api/bookings').json()==[]

def test_capacity(client):
    with client.app.state.db.write() as c:c.execute(update(sessions).values(capacity=1))
    cid=prepare(client); assert reply(client,cid,'হ্যাঁ').json()['outcome']=='BOOKED'
    cid2=client.post('/api/calls').json()['call_id'];reply(client,cid2,'সিরিয়াল');r=reply(client,cid2,'১').json()
    assert r['stage']=='slot' and '২.' not in r['reply']

def test_uncertain_and_audio_disabled(client):
    cid=client.post('/api/calls').json()['call_id'];assert reply(client,cid,'অজানা').json()['outcome']=='OPEN';assert reply(client,cid,'অজানা').json()['outcome']=='ESCALATED'
    assert client.post(f'/api/calls/{cid}/audio',json={'wav_base64':'AAAA'}).status_code==503
