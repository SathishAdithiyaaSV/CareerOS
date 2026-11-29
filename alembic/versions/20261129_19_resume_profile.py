"""Store editable resume contact details and supplemental sections per user."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261129_19"
down_revision = "20261129_18"
branch_labels = depends_on = None


def upgrade():
    op.add_column("user_profiles", sa.Column("resume_details", JSONB, nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("user_profiles", "resume_details")
