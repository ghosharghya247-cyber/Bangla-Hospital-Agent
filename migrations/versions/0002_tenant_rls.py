"""Enforce tenant isolation and grant the separate runtime group access."""

from alembic import op

from app.foundation.schema_v1 import metadata

revision = "0002_tenant_rls"
down_revision = "0001_foundation"


def upgrade():
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE FUNCTION bha_touch_updated() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_utc = statement_timestamp();
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        DO $$
        BEGIN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO bha_runtime', current_schema());
        END;
        $$
    """)
    for table in metadata.sorted_tables:
        name = table.name
        key = "id" if name == "hospitals" else "hospital_id"
        condition = f"{key} = nullif(current_setting('bha.hospital_id', true), '')"
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_context ON {name} TO bha_runtime USING ({condition}) WITH CHECK ({condition})")
        access = "SELECT, INSERT" if name == "audit_log" else "SELECT, INSERT, UPDATE, DELETE"
        op.execute(f"GRANT {access} ON TABLE {name} TO bha_runtime")
        op.execute(f"CREATE TRIGGER touch_updated BEFORE UPDATE ON {name} FOR EACH ROW EXECUTE FUNCTION bha_touch_updated()")


def downgrade():
    if op.get_context().dialect.name != "postgresql":
        return
    for table in reversed(metadata.sorted_tables):
        name = table.name
        op.execute(f"DROP TRIGGER touch_updated ON {name}")
        op.execute(f"DROP POLICY tenant_context ON {name}")
        op.execute(f"ALTER TABLE {name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE {name} FROM bha_runtime")
    op.execute("DROP FUNCTION bha_touch_updated()")
