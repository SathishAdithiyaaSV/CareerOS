"""Add user-confirmed projects and evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_05"
down_revision = "20261128_04"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("description", sa.Text()))
    op.create_index("ix_projects_user_id", "projects", ["user_id"])
    op.create_table("project_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False), sa.Column("source", sa.String(40), nullable=False))
    op.create_index("ix_project_evidence_project_id", "project_evidence", ["project_id"])


def downgrade():
    op.drop_table("project_evidence")
    op.drop_table("projects")
