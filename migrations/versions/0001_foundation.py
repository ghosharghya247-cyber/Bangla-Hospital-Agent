"""Create Phase 02 foundation on a fresh database."""

from alembic import op

from app.foundation.schema_v1 import metadata

revision = "0001_foundation"
down_revision = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
