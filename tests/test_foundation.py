"""Phase 02 API and RLS acceptance tests with synthetic credentials."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from app.foundation import schema_v1 as s
from app.foundation.database import FoundationDatabase
from app.foundation.identity import IdentitySettings, StaffIdentity
from app.foundation.seed import seed
from app.main import create_app
from app.phase02 import build_api


@pytest.fixture
def secured(tmp_path, monkeypatch, request):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    use_postgres = request.config.getoption("--postgres")
    if use_postgres:
        _, owner_url = request.getfixturevalue("postgres_setup")
        url = owner_url.set(username="bha_api", password="local_phase02_only")
    else:
        url = f"sqlite:///{tmp_path / 'foundation.db'}"
        monkeypatch.setenv("MIGRATION_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    db = FoundationDatabase(url)
    seed(db)
    seed(db)
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    jwk.update(kid="local-test", use="sig", alg="RS256")
    settings = IdentitySettings(bridge_lines={
        "line-demo-a": {"tenant": "demo-a", "token_sha256": sha256(b"bridge-a").hexdigest()},
        "line-demo-b": {"tenant": "demo-b", "token_sha256": sha256(b"bridge-b").hexdigest()},
    })

    def token(tenant="demo-a", role="hospital-admin", *, signing_key=private, **override):
        prefix = 1 if tenant == "demo-a" else 2
        suffix = 1 if role == "hospital-admin" else 2
        now = datetime.now(UTC)
        claims = {
            "aud": settings.audience, "iss": settings.issuer, "hospital_id": tenant, "typ": "Bearer",
            "sub": f"00000000-0000-4000-8000-{prefix * 10 + suffix:012d}",
            "azp": settings.staff_client, "iat": now, "exp": now + timedelta(minutes=1), "realm_access": {"roles": [role]},
        }
        return {"Authorization": "Bearer " + jwt.encode(
            claims | override, signing_key, algorithm="RS256", headers={"kid": "local-test"})}

    identity = StaffIdentity(db, settings, load_keys=lambda: [jwk])
    with TestClient(build_api(db, identity, tmp_path, verify_role=use_postgres)) as client:
        yield client, db, token
    command.downgrade(Config("alembic.ini"), "base")
    if not use_postgres:
        with db.engine.connect() as connection:
            assert not connection.scalar(text("SELECT count(*) FROM sqlite_master WHERE name = 'hospitals'"))
    db.engine.dispose()


def test_mock_profile_is_single_tenant(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'demo.db'}")) as client:
        headers = {"X-Demo-Tenant": "demo-b"}
        greeting = client.post("/api/calls", headers=headers).json()["reply"]
        assert "হাসপাতাল A" in greeting
        assert "হাসপাতাল B" not in greeting


def test_staff_identity_rejects_forgery_and_enforces_current_membership(secured):
    client, _, token = secured
    assert client.get("/api/calls", headers={"X-Demo-Tenant": "demo-a"}).status_code == 401
    for bad_token in (
        token(aud="other"), token(azp="other"), token(iss="http://127.0.0.1:8081/realms/other"),
        token(exp=datetime.now(UTC) - timedelta(seconds=1)),
        token(signing_key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
    ):
        assert client.get("/api/calls", headers=bad_token).status_code == 401
    assert client.get("/api/calls", headers=token(realm_access={"roles": ["front-desk"]})).status_code == 403
    assert client.get("/api/calls", headers=token(hospital_id="demo-b")).status_code == 403
    front = token(role="front-desk")
    assert client.get("/api/calls", headers=front).status_code == 200
    assert client.get("/api/setup/doctors", headers=front).status_code == 403
    assert client.get("/api/team", headers=front).status_code == 403
    subject = "00000000-0000-4000-8000-000000000012"
    assert client.put(f"/api/team/{subject}", headers=token(),
                      json={"active": False, "role": "front-desk"}).status_code == 200
    assert client.get("/api/calls", headers=front).status_code == 403


def test_crud_next_call_and_tenant_foreign_key(secured):
    client, db, token = secured
    a = token() | {"X-Demo-Tenant": "demo-b"}
    b = token("demo-b")
    response = client.post("/api/setup/departments", headers=a, json={"name_bn": "নতুন বিভাগ"})
    assert response.status_code == 201, response.text
    department = response.json()["id"]
    assert client.get(f"/api/setup/departments/{department}", headers=b).status_code == 404
    doctor = {"name": "ডা. নতুন", "department_id": department, "fee": 321, "serial_limit": 10}
    assert client.post("/api/setup/doctors", headers=b, json=doctor).status_code == 409
    assert client.post("/api/setup/doctors", headers=a, json=doctor | {"hospital_id": "demo-b"}).status_code == 422
    new = client.post("/api/setup/doctors", headers=a, json=doctor)
    assert new.status_code == 201, new.text
    call = client.post("/api/calls", headers=a).json()["call_id"]
    reply = client.post(f"/api/calls/{call}/turn", headers=a, json={"text": "ডাক্তার"}).json()["reply"]
    assert "ডা. নতুন (নতুন বিভাগ) ফি 321" in reply
    assert client.get(f"/api/calls/{call}", headers=b).status_code == 404
    with pytest.raises(IntegrityError), db.transaction("demo-b") as c:
        c.execute(s.doctors.insert().values(id="cross", hospital_id="demo-b", **doctor))
    assert client.delete(f"/api/setup/doctors/{new.json()['id']}", headers=a).status_code == 204
    assert client.delete(f"/api/setup/departments/{department}", headers=a).status_code == 204
    with db.transaction("demo-a") as c:
        assert len(c.execute(select(s.audit).where(s.audit.c.hospital_id == "demo-a")).all()) == 4
    assert client.post("/api/setup/faqs", headers=a, json={
        "question": "ভিজিটর প্রবেশপথ কোথায়", "answer": "ডেমো প্রবেশপথ পূর্ব দিকে।", "category": "directions",
    }).status_code == 201
    call = client.post("/api/calls", headers=a).json()["call_id"]
    result = client.post(f"/api/calls/{call}/turn", headers=a, json={"text": "ভিজিটর প্রবেশপথ কোথায়?"})
    assert result.json()["reply"] == "ডেমো প্রবেশপথ পূর্ব দিকে।"


def test_bridge_line_and_recordings_are_scoped(secured, tmp_path):
    client, db, token = secured
    a = {"Authorization": "Bearer bridge-a", "X-Trusted-Line": "line-demo-a", "X-Demo-Tenant": "demo-b"}
    b = {"Authorization": "Bearer bridge-b", "X-Trusted-Line": "line-demo-b"}
    assert client.post("/api/bridge/calls", headers=token()).status_code == 401
    assert client.post("/api/bridge/calls", headers=a | {"X-Trusted-Line": "line-demo-b"}).status_code == 401
    call = client.post("/api/bridge/calls", headers=a).json()["call_id"]
    assert client.post(f"/api/bridge/calls/{call}/turn", headers=b, json={"text": "booking"}).status_code == 404
    for message in ("booking", "১", "১", "নমুনা রোগী", "২৫", "01000000000", "হ্যাঁ"):
        result = client.post(f"/api/bridge/calls/{call}/turn", headers=a, json={"text": message})
        assert result.status_code == 200
    assert result.json()["stage"] == "confirm"
    assert client.get("/api/bookings", headers=token()).json() == []
    with db.transaction("demo-a") as c:
        c.execute(s.recordings.insert().values(hospital_id="demo-a", id="recording", call_id=call,
                  track="caller", storage_key="synthetic.wav", content_type="audio/wav"))
    with pytest.raises(IntegrityError), db.transaction("demo-b") as c:
        c.execute(s.recordings.insert().values(hospital_id="demo-b", id="recording", call_id=call,
                  track="caller", storage_key="synthetic.wav", content_type="audio/wav"))
    folder = tmp_path / "demo-a"
    folder.mkdir()
    wav = folder / "synthetic.wav"
    fixture = Path("fixtures/voice/clean/silence.wav")
    wav.write_bytes(fixture.read_bytes())
    path = f"/api/calls/{call}/recordings/recording"
    assert client.get(path, headers=token("demo-b")).status_code == 404
    assert client.get(path, headers=token()).content == wav.read_bytes()
    listing = f"/api/calls/{call}/recordings"
    assert client.get(listing, headers=token("demo-b")).status_code == 404
    assert client.get(listing, headers=token()).json() == [{
        "id": "recording", "track": "caller", "content_type": "audio/wav", "duration_ms": None,
    }]


def test_secured_booking_allocates_tenant_patient_codes(secured):
    client, db, token = secured
    for tenant in ("demo-a", "demo-b"):
        headers = token(tenant)
        call = client.post("/api/calls", headers=headers).json()["call_id"]
        for message in ("booking", "১", "১", "নমুনা রোগী", "২৫", "01000000000", "হ্যাঁ"):
            response = client.post(f"/api/calls/{call}/turn", headers=headers, json={"text": message})
            assert response.status_code == 200, response.text
        assert response.json()["outcome"] == "BOOKED"
        with db.transaction(tenant) as c:
            assert c.scalar(select(s.patients.c.patient_code).where(s.patients.c.hospital_id == tenant)) == "RH-000001"


@pytest.fixture
def postgres_setup(pytestconfig, monkeypatch):
    if not pytestconfig.getoption("--postgres"):
        pytest.skip("Requires --postgres and a disposable server with the Phase 02 runtime roles")
    import os

    admin = create_engine(os.environ["TEST_POSTGRES_URL"], connect_args={"connect_timeout": 5})
    schema = f"phase02_{uuid4().hex}"
    with admin.begin() as c:
        c.execute(CreateSchema(schema))
    url = admin.url.update_query_dict({"options": f"-csearch_path={schema}", "connect_timeout": "5"})
    monkeypatch.setenv("MIGRATION_DATABASE_URL", url.render_as_string(hide_password=False))
    try:
        yield admin, url
    finally:
        with admin.begin() as c:
            c.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def test_postgresql_migrations_forced_rls_and_pool_reset(postgres_setup):
    _, url = postgres_setup
    settings = Config("alembic.ini")
    command.upgrade(settings, "head")
    runtime = url.set(username="bha_api", password="local_phase02_only")
    db = FoundationDatabase(runtime)
    try:
        db.verify_runtime_role()
        seed(db)
        with db.engine.connect() as c:
            assert c.execute(select(s.hospitals.c.id)).all() == []
        with db.transaction("demo-a") as c:
            first = c.scalar(text("SELECT pg_backend_pid()"))
            assert c.execute(select(s.hospitals.c.id)).scalars().all() == ["demo-a"]
            assert c.execute(s.hospitals.update().where(s.hospitals.c.id == "demo-b")
                             .values(name="wrong")).rowcount == 0
        with db.engine.connect() as c:
            assert c.scalar(text("SELECT pg_backend_pid()")) == first
            assert c.execute(select(s.hospitals.c.id)).all() == []
            c.execute(text("SELECT set_config('bha.hospital_id', 'demo-a', false)"))
            c.commit()
        with db.engine.connect() as c:
            assert c.execute(select(s.hospitals.c.id)).all() == []
        with pytest.raises(DBAPIError), db.transaction("demo-a") as c:
            c.execute(s.departments.insert().values(hospital_id="demo-b", id="bad", name_bn="invalid"))
        with db.transaction("demo-b") as c:
            assert c.execute(select(s.hospitals.c.id)).scalars().all() == ["demo-b"]
        with pytest.raises(IntegrityError), db.transaction("demo-a") as c:
            c.execute(s.doctors.insert().values(hospital_id="demo-a", id="bad", name="invalid",
                      department_id="missing", fee=0, serial_limit=1))
    finally:
        db.engine.dispose()
    command.downgrade(settings, "base")
    owner = create_engine(url)
    try:
        with owner.connect() as c:
            assert c.scalar(text("SELECT to_regclass('hospitals')")) is None
    finally:
        owner.dispose()
