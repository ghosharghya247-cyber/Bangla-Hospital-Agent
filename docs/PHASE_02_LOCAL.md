# Phase 02 local foundation

The secured local API uses PostgreSQL and Keycloak. The single-tenant simulator still uses its original SQLite file and runs with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Stop it before running the secured API on port 8000.

## Start a fresh synthetic lab

Use a new Compose project name with cached PostgreSQL and Keycloak images. This creates a new PostgreSQL volume and a separate local Keycloak realm. The database initialization script creates the disposable `bha_api` login and `bha_runtime` group on a fresh volume. Existing PostgreSQL volumes need an explicitly prepared fresh database and roles. The migration deliberately rejects conflicting starter table names. Keep earlier SQLite and PostgreSQL demo data in place. The Phase 02 database is seeded independently without importing those records.

```bash
conda activate hospital-agent
python -m pip install -r requirements-dev.txt
docker compose --profile phase02 config -q
docker compose -p hospital-phase02 --profile phase02 up -d --wait --pull never db
docker compose -p hospital-phase02 --profile phase02 up -d --pull never keycloak

export MIGRATION_DATABASE_URL=postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital
python -m alembic upgrade head
unset MIGRATION_DATABASE_URL
export DATABASE_URL=postgresql+psycopg://bha_api:local_phase02_only@127.0.0.1:5433/hospital
export STT_BACKEND=mock TTS_BACKEND=mock INTENT_BACKEND=rules
python -m app.foundation.seed
python -m uvicorn app.phase02:create_app --factory --host 127.0.0.1 --port 8000
```

To use a locally built API image instead, stop the host Uvicorn process and run `docker compose -p hospital-phase02 --profile phase02 up -d --build api` after migration and seed. Image pulls and builds may need separate authorization. Keep the lab on loopback. `docker compose -p hospital-phase02 --profile phase02 down` retains its volumes.

## Verify identity and role boundaries

In a second terminal, run the login command and open the printed browser URL. It uses an authorization code and PKCE with a loopback callback. Keycloak reads the realm fixture at its first startup. For tenant A, the admin is `demo-a-1@example.test` with password `OnlyLocal-demo-a-1-Lab`. The front-desk account is `demo-a-2@example.test` with password `OnlyLocal-demo-a-2-Lab`. Tenant B accounts use the same pattern with `demo-b`. These credentials are synthetic and local only.

```bash
bha_token=$(python -m scripts.phase02_login)
curl -fsS -H "Authorization: Bearer $bha_token" http://127.0.0.1:8000/api/setup/doctors
curl -fsS -H "Authorization: Bearer $bha_token" http://127.0.0.1:8000/api/calls
unset bha_token
```

For a front-desk token, the setup and team endpoints should return HTTP 403. With only `X-Demo-Tenant` they should return HTTP 401. Repeat with both admin accounts to confirm tenant-specific rows. The test realm uses Keycloak’s browser login and 15-minute SSO idle configuration. The access token lasts 60 seconds. For optional TOTP enrollment, assign the **Configure OTP** required action to a synthetic user in the local Keycloak console, enroll on their next login, and verify later browser logins prompt for a code. The API checks active database membership on every request. Team membership deactivation is immediate at the API. Role changes must agree with Keycloak. New account invitations and IdP-to-application provisioning remain open. See the [Keycloak container guide](https://www.keycloak.org/server/containers) and [server administration guide](https://www.keycloak.org/docs/latest/server_admin/).

The admin routes provide CRUD at `/api/setup/{kind}`. Kinds are `lines`, `departments`, `doctors`, `schedules`, `leave`, `sessions`, `packages`, and `faqs`. The singleton at `/api/setup/hospital` supports GET and PUT. Weekly schedules are stored separately from dated sessions. Create dated sessions explicitly for booking. Leave blocks new slot offers. The dialogue reads the current department, doctor, fee, exact FAQ question, valid named package, and configured hospital address or hours. Account lifecycle is separate from tenant setup.

The bridge routes under `/api/bridge/calls` require a provisioned per-line bearer secret. Set `TRUSTED_LINES_JSON` before startup to a JSON object keyed by line ID, with `tenant` and the SHA-256 hex digest `token_sha256` for each high-entropy local secret. Authenticate with that secret and send its configured `X-Trusted-Line`. The API checks that the line exists and is active for the server-mapped tenant. The bridge only operates its own calls. Asterisk integration remains outside this phase.

Temporary recording files may be placed under `PRIVATE_RECORDINGS_DIR/<hospital_id>/<storage_key>` and linked through recording metadata for synthetic tests. Keep the storage directory writable only by its trusted worker. The endpoint checks staff identity, tenant, call and recording ID, and logs access. There is no recording capture in this phase.

## Verify the database gate

Refresh the dependencies in your active Python environment before running the tests. Phase 02 adds Alembic and PyJWT, so an environment set up for an earlier phase can still run the text demo while pytest fails during collection.

```bash
conda activate hospital-agent
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
python -m scripts.verify_phase00
```

With Docker running and the PostgreSQL 16 image cached, start a fresh **disposable** database before running the integration tests.

```bash
docker compose -p hospital-phase02-test up -d --wait --pull never db
TEST_POSTGRES_URL=postgresql+psycopg://demo:local_demo_only@127.0.0.1:5433/hospital \
  python -m pytest -q --postgres tests/test_demo.py tests/test_foundation.py
docker compose -p hospital-phase02-test down
```

The test fixture creates and drops a separate schema per test and expects the disposable runtime login from the initialization SQL. It verifies upgrade and downgrade, role and tenant boundaries, direct SQL filtering and rejected writes, and reset of a reused connection. Run full downgrade only on disposable data. The runtime login can set a tenant context because it serves all tenants. Keep that credential and arbitrary SQL out of client and model access. RLS is a second enforcement layer for the application’s authenticated tenant context.

TLS, encrypted storage and backups, the full team invitation workflow, live recording, backup and restore drills, and the real Keycloak browser acceptance still require evidence. Phase 01 has a separate conditional voice gate.
