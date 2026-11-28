"""Link explicitly reviewed messages to applications."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_14"
down_revision = "20261128_13"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("email_application_links", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("email_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("email_messages.id"), nullable=False, unique=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("confirmed_by_user", sa.Boolean(), nullable=False))
    op.create_index("ix_email_application_links_application_id", "email_application_links", ["application_id"])


def downgrade():
    op.drop_table("email_application_links")
