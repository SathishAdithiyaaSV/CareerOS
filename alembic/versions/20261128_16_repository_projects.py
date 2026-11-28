"""Link existing scanned repositories to individual project records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261128_16"
down_revision = "20261128_15"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("repository_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_projects_repository_id", "projects", "repositories", ["repository_id"], ["id"])
    op.create_unique_constraint("uq_projects_repository_id", "projects", ["repository_id"])
    op.execute("""
        INSERT INTO projects (id, user_id, repository_id, title, description, created_at)
        SELECT gen_random_uuid(), user_id, id, left(split_part(full_name, '/', 2), 200), description, now()
        FROM repositories
    """)


def downgrade():
    # Existing imported projects remain as standalone projects rather than being deleted.
    op.drop_constraint("uq_projects_repository_id", "projects", type_="unique")
    op.drop_constraint("fk_projects_repository_id", "projects", type_="foreignkey")
    op.drop_column("projects", "repository_id")
