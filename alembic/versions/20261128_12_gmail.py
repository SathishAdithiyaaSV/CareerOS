"""Add Gmail account and minimal message metadata."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_12"
down_revision = "20261128_11"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("email_accounts", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("email", sa.String(320), nullable=False), sa.Column("encrypted_refresh_token", sa.Text(), nullable=False),
        sa.Column("history_id", sa.String(100)), sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("auto_sync", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)), sa.Column("last_scheduled_at", sa.DateTime(timezone=True)))
    op.create_index("ix_email_accounts_user_id", "email_accounts", ["user_id"])
    op.create_table("email_messages", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("email_account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("email_accounts.id"), nullable=False),
        sa.Column("provider_message_id", sa.String(200), nullable=False), sa.Column("provider_thread_id", sa.String(200)),
        sa.Column("sender", sa.String(500)), sa.Column("subject", sa.Text()), sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("classification", sa.String(40), nullable=False), sa.UniqueConstraint("email_account_id", "provider_message_id"))
    op.create_index("ix_email_messages_email_account_id", "email_messages", ["email_account_id"])


def downgrade():
    op.drop_table("email_messages")
    op.drop_table("email_accounts")
