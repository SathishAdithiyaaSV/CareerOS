"""Add expiring OAuth state and encrypted GitHub connection."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_07"
down_revision = "20261128_06"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("oauth_states", sa.Column("state_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_oauth_states_user_id", "oauth_states", ["user_id"])
    op.create_table("github_connections", sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("github_user_id", sa.BigInteger(), nullable=False), sa.Column("login", sa.String(255), nullable=False),
        sa.Column("encrypted_token", sa.Text(), nullable=False))


def downgrade():
    op.drop_table("github_connections")
    op.drop_table("oauth_states")
