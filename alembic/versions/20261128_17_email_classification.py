"""Store local email classification and explicit cloud consent."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_17"
down_revision = "20261128_16"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("email_accounts", sa.Column("cloud_analysis_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("email_messages", sa.Column("classifier_label", sa.String(40)))
    op.add_column("email_messages", sa.Column("classifier_score", sa.Float()))
    op.add_column("email_messages", sa.Column("local_category", sa.String(40)))
    op.add_column("email_messages", sa.Column("analysis_status", sa.String(40)))
    op.add_column("email_messages", sa.Column("extracted_data", postgresql.JSONB()))


def downgrade():
    for name in ("extracted_data", "analysis_status", "local_category", "classifier_score", "classifier_label"):
        op.drop_column("email_messages", name)
    op.drop_column("email_accounts", "cloud_analysis_enabled")
