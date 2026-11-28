"""Store unreviewed structured job extraction results."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_10"
down_revision = "20261128_09"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("job_extractions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_runs.id"), nullable=False, unique=True),
        sa.Column("source_hash", sa.String(64), nullable=False), sa.Column("model", sa.String(120), nullable=False),
        sa.Column("requirements", postgresql.JSONB(), nullable=False))
    op.create_index("ix_job_extractions_user_id", "job_extractions", ["user_id"])
    op.create_index("ix_job_extractions_job_id", "job_extractions", ["job_id"])


def downgrade():
    op.drop_table("job_extractions")
