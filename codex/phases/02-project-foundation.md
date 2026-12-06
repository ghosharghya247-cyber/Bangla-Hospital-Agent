# Phase 02 — Repository, schema, identity and tenant isolation

**SRS references:** FR-6.1–6.5, FR-7.2–7.3; NFR-6,7,9,12,13; SRS §6

## Instructions

Evolve the prototype into a modular monolith with FastAPI domain modules, SQLAlchemy and Alembic migrations. Model all SRS entities: hospital/line, users/roles, departments, doctors, weekly schedules/leaves, concrete sessions, packages, FAQs, patients, calls/turns/recording metadata, holds/serials, requests, SMS/outbox, audit. Use composite tenant foreign keys, uniqueness and indexes, UTC timestamps with Dhaka display, patient codes scoped per tenant. Add local Keycloak via Compose (or equivalent approved OSS identity) with email/password, OTP capability and idle session policy. Validate issuer/audience/signature and roles; remove header-based access except explicit isolated test fixtures. Establish PostgreSQL RLS with non-owner application role, transaction-local tenant context and pool reset. Resolve call tenant from trusted line mapping, not client/model. Add configuration CRUD and safe synthetic seed. Plan migration from starter SQLite data without preserving fake data unless user requests it.

## Acceptance gate

Migrations upgrade/downgrade on throwaway PostgreSQL; two tenants seeded; authenticated role tests, direct SQL/RLS tests, forged token/header rejection and cross-tenant relation/media denial. Front-desk cannot administer setup/team. Local mock path remains runnable. Run PostgreSQL integration suite; no claim if DB not available.

## Required handoff

List changed files, test commands and actual output, SRS coverage, unresolved gaps, manual setup steps and next phase prerequisites. Update BUILD_LOG and PROTOTYPE_SCOPE. Stop for review.
