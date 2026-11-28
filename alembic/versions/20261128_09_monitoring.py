"""Persist per-user monitoring controls."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_09"
down_revision = "20261128_08"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("monitoring_controls",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("stopped_at", sa.DateTime(timezone=True)))
    op.execute("INSERT INTO monitoring_controls (user_id, enabled) SELECT id, true FROM users")


def downgrade():
    op.drop_table("monitoring_controls")
