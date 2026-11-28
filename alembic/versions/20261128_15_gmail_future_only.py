"""Start Gmail monitoring from a new checkpoint; retain existing messages."""
from alembic import op
import sqlalchemy as sa

revision = "20261128_15"
down_revision = "20261128_14"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("email_accounts", sa.Column("monitoring_started_at", sa.DateTime(timezone=True)))
    # Existing accounts establish a new baseline on their next sync. Previously
    # stored metadata is preserved, but old checkpoints must not be replayed.
    op.execute("UPDATE email_accounts SET history_id = NULL")


def downgrade():
    op.drop_column("email_accounts", "monitoring_started_at")
