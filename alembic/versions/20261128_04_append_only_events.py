"""Enforce append-only application event history.

Revision ID: 20261128_04
Revises: 20261128_03
"""
from alembic import op

revision = "20261128_04"
down_revision = "20261128_03"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION prevent_application_event_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'application events are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER application_events_append_only
        BEFORE UPDATE OR DELETE ON application_events
        FOR EACH ROW EXECUTE FUNCTION prevent_application_event_change()
    """)


def downgrade():
    op.execute("DROP TRIGGER application_events_append_only ON application_events")
    op.execute("DROP FUNCTION prevent_application_event_change()")
