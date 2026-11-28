"""Persist bounded public repository evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_08"
down_revision = "20261128_07"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("repositories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False), sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()), sa.Column("default_branch", sa.String(255), nullable=False),
        sa.Column("readme_path", sa.Text()), sa.Column("readme_sha", sa.String(128)), sa.Column("readme_text", sa.Text()),
        sa.Column("last_scanned_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("user_id", "github_repo_id"))
    op.create_index("ix_repositories_user_id", "repositories", ["user_id"])


def downgrade():
    op.drop_table("repositories")
