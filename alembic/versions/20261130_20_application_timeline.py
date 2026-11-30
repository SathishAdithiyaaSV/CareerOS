"""Record email-driven stages and preserve untracked application histories."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "20261130_20"
down_revision = "20261129_19"
branch_labels = depends_on = None


def upgrade():
    op.add_column("applications", sa.Column("tracked", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("application_events", sa.Column("note", sa.Text()))
    op.add_column("application_events", sa.Column("email_message_id", UUID(), sa.ForeignKey("email_messages.id"), unique=True))
    op.execute("""
        INSERT INTO application_events (id, application_id, new_status, source, created_at, email_message_id)
        SELECT gen_random_uuid(), l.application_id, s.stage, 'email', coalesce(m.received_at,m.created_at), m.id
        FROM email_application_links l JOIN email_messages m ON m.id=l.email_message_id
        JOIN (VALUES ('interview','INTERVIEW'), ('assessment','ASSESSMENT'), ('offer','SELECTED'),
                     ('rejection','REJECTED'), ('confirmation','APPLIED')) s(kind,stage)
          ON s.kind=m.extracted_data->>'event'
        WHERE NOT l.confirmed_by_user
    """)
    op.execute("""
        UPDATE applications a SET status=e.new_status,
          applied_at=coalesce(a.applied_at,(SELECT min(created_at) FROM application_events
                    WHERE application_id=a.id AND new_status='APPLIED'))
        FROM (SELECT DISTINCT ON (application_id) application_id,new_status FROM application_events
              ORDER BY application_id,created_at DESC,id DESC) e
        WHERE e.application_id=a.id AND EXISTS
              (SELECT 1 FROM application_events WHERE application_id=a.id AND source='email')
    """)


def downgrade():
    op.drop_column("application_events", "email_message_id")
    op.drop_column("application_events", "note")
    op.drop_column("applications", "tracked")
