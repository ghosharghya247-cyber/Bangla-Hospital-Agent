"""Transactions for the secured profile, including PostgreSQL tenant context."""
from contextlib import contextmanager

from sqlalchemy import event, text

from app.db import Database


class FoundationDatabase(Database):
    def __init__(self, url):
        super().__init__(url)
        if self.engine.dialect.name == "postgresql":
            event.listen(self.engine, "reset", self.reset_tenant)

    @staticmethod
    def reset_tenant(connection, _record, state):
        if state.terminate_only:
            return
        connection.rollback()
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('bha.hospital_id', '', false)")
        connection.commit()

    @contextmanager
    def transaction(self, tenant):
        with self.write() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(
                    text("SELECT set_config('bha.hospital_id', :tenant, true)"),
                    {"tenant": tenant},
                )
            yield connection

    def verify_runtime_role(self):
        if self.engine.dialect.name != "postgresql":
            raise RuntimeError("The secured profile requires PostgreSQL")
        with self.engine.connect() as connection:
            safe = connection.execute(text("""
                SELECT NOT r.rolsuper AND NOT r.rolbypassrls AND NOT r.rolcreaterole
                       AND NOT r.rolcreatedb AND pg_has_role(r.oid, 'bha_runtime', 'USAGE')
                       AND NOT EXISTS (
                           SELECT 1 FROM pg_class c
                           WHERE c.relnamespace = current_schema()::regnamespace
                             AND c.relkind IN ('r','p')
                             AND pg_has_role(r.oid, c.relowner, 'MEMBER')
                       )
                FROM pg_roles r WHERE r.rolname = current_user
            """)).scalar_one()
            if not safe:
                raise RuntimeError("The API requires a non-owner, non-bypass PostgreSQL runtime role")
            policies = connection.execute(text("""
                SELECT c.relname FROM pg_class c
                JOIN pg_policy p ON p.polrelid = c.oid AND p.polname = 'tenant_context'
                WHERE c.relnamespace = current_schema()::regnamespace
                  AND c.relrowsecurity AND c.relforcerowsecurity
            """)).scalars().all()
            from app.foundation.schema_v1 import metadata

            if set(policies) != set(metadata.tables):
                raise RuntimeError("Apply the Phase 02 PostgreSQL migrations before starting the API")
