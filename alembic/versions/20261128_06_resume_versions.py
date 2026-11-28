"""Add immutable generated resume versions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_06"
down_revision = "20261128_05"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("resume_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("tex", sa.Text(), nullable=False),
        sa.Column("pdf", sa.LargeBinary(), nullable=False), sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False), sa.UniqueConstraint("user_id", "job_id", "version"))
    op.create_index("ix_resume_versions_user_id", "resume_versions", ["user_id"])
    op.create_index("ix_resume_versions_job_id", "resume_versions", ["job_id"])
    op.execute("""CREATE FUNCTION prevent_resume_version_change() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'resume versions are immutable'; END; $$ LANGUAGE plpgsql""")
    op.execute("CREATE TRIGGER resume_versions_immutable BEFORE UPDATE OR DELETE ON resume_versions FOR EACH ROW EXECUTE FUNCTION prevent_resume_version_change()")


def downgrade():
    op.execute("DROP TRIGGER resume_versions_immutable ON resume_versions")
    op.execute("DROP FUNCTION prevent_resume_version_change()")
    op.drop_table("resume_versions")
