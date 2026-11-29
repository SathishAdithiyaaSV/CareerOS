"""Persist individually evidenced project and job skills."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "20261129_18"
down_revision = "20261128_17"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("skill_indexes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), unique=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), unique=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("extractor", sa.String(200), nullable=False),
        sa.Column("embedding_model", sa.String(200), nullable=False),
        sa.CheckConstraint("num_nonnulls(project_id, job_id) = 1", name="skill_index_one_source"))
    op.create_table("indexed_skills",
        sa.Column("index_id", sa.Uuid(), sa.ForeignKey("skill_indexes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("name", sa.String(120), primary_key=True),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False))


def downgrade():
    op.drop_table("indexed_skills")
    op.drop_table("skill_indexes")
