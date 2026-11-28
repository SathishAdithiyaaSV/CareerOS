"""Add 384-dimensional local embedding indexes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

revision = "20261128_11"
down_revision = "20261128_10"
branch_labels = None
depends_on = None


def upgrade():
    for name, foreign_key, parent in (("project_embeddings", "project_id", "projects.id"), ("job_embeddings", "job_id", "jobs.id")):
        op.create_table(name,
            sa.Column(foreign_key, postgresql.UUID(as_uuid=True), sa.ForeignKey(parent), primary_key=True),
            sa.Column("content_hash", sa.String(64), nullable=False),
            sa.Column("embedding_model", sa.String(200), nullable=False),
            sa.Column("embedding", Vector(384), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table("job_embeddings")
    op.drop_table("project_embeddings")
