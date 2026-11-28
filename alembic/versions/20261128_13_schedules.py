"""Add opt-in source monitoring settings."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_13"
down_revision = "20261128_12"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("monitoring_controls", sa.Column("job_boards", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("monitoring_controls", sa.Column("github_daily", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("monitoring_controls", sa.Column("last_job_scheduled_at", sa.DateTime(timezone=True)))
    op.add_column("monitoring_controls", sa.Column("last_github_scheduled_at", sa.DateTime(timezone=True)))


def downgrade():
    for name in ("last_github_scheduled_at", "last_job_scheduled_at", "github_daily", "job_boards"):
        op.drop_column("monitoring_controls", name)
