from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector

from app.db.base import Base, UUIDTimestampMixin


class User(UUIDTimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    resume_details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    education: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    experience: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    graduation_year: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MonitoringControl(Base):
    __tablename__ = "monitoring_controls"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    job_boards: Mapped[list[str]] = mapped_column(JSONB, default=list)
    github_daily: Mapped[bool] = mapped_column(Boolean, default=False)
    last_job_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_github_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSkill(UUIDTimestampMixin, Base):
    __tablename__ = "user_skills"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    skill_name: Mapped[str] = mapped_column(String(120))
    proficiency: Mapped[str | None] = mapped_column(String(40))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Project(UUIDTimestampMixin, Base):
    __tablename__ = "projects"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    repository_id: Mapped[UUID | None] = mapped_column(ForeignKey("repositories.id"), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)


class ProjectEvidence(UUIDTimestampMixin, Base):
    __tablename__ = "project_evidence"
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40), default="user_confirmed")


class ProjectEmbedding(Base):
    __tablename__ = "project_embeddings"
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding_model: Mapped[str] = mapped_column(String(200))
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobEmbedding(Base):
    __tablename__ = "job_embeddings"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding_model: Mapped[str] = mapped_column(String(200))
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OAuthState(Base):
    __tablename__ = "oauth_states"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GitHubConnection(Base):
    __tablename__ = "github_connections"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    github_user_id: Mapped[int] = mapped_column(BigInteger)
    login: Mapped[str] = mapped_column(String(255))
    encrypted_token: Mapped[str] = mapped_column(Text)


class EmailAccount(UUIDTimestampMixin, Base):
    __tablename__ = "email_accounts"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(320))
    encrypted_refresh_token: Mapped[str] = mapped_column(Text)
    history_id: Mapped[str | None] = mapped_column(String(100))
    monitoring_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    cloud_analysis_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailMessage(UUIDTimestampMixin, Base):
    __tablename__ = "email_messages"
    __table_args__ = (UniqueConstraint("email_account_id", "provider_message_id"),)
    email_account_id: Mapped[UUID] = mapped_column(ForeignKey("email_accounts.id"), index=True)
    provider_message_id: Mapped[str] = mapped_column(String(200))
    provider_thread_id: Mapped[str | None] = mapped_column(String(200))
    sender: Mapped[str | None] = mapped_column(String(500))
    subject: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    classification: Mapped[str] = mapped_column(String(40), default="UNCERTAIN")
    classifier_label: Mapped[str | None] = mapped_column(String(40))
    classifier_score: Mapped[float | None] = mapped_column(Float)
    local_category: Mapped[str | None] = mapped_column(String(40))
    analysis_status: Mapped[str | None] = mapped_column(String(40))
    extracted_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class EmailApplicationLink(UUIDTimestampMixin, Base):
    __tablename__ = "email_application_links"
    email_message_id: Mapped[UUID] = mapped_column(ForeignKey("email_messages.id"), unique=True)
    application_id: Mapped[UUID] = mapped_column(ForeignKey("applications.id"), index=True)
    confirmed_by_user: Mapped[bool] = mapped_column(Boolean, default=True)


class Repository(UUIDTimestampMixin, Base):
    __tablename__ = "repositories"
    __table_args__ = (UniqueConstraint("user_id", "github_repo_id"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    github_repo_id: Mapped[int] = mapped_column(BigInteger)
    full_name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    default_branch: Mapped[str] = mapped_column(String(255))
    readme_path: Mapped[str | None] = mapped_column(Text)
    readme_sha: Mapped[str | None] = mapped_column(String(128))
    readme_text: Mapped[str | None] = mapped_column(Text)
    last_scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResumeVersion(UUIDTimestampMixin, Base):
    __tablename__ = "resume_versions"
    __table_args__ = (UniqueConstraint("user_id", "job_id", "version"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    tex: Mapped[str] = mapped_column(Text)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    checksum: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Job(UUIDTimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    source: Mapped[str] = mapped_column(String(40), index=True)
    external_id: Mapped[str] = mapped_column(String(120))
    company: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(255))
    employment_type: Mapped[str | None] = mapped_column(String(80))
    application_url: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class JobExtraction(UUIDTimestampMixin, Base):
    __tablename__ = "job_extractions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("agent_runs.id"), unique=True)
    source_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(120))
    requirements: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Application(UUIDTimestampMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    status: Mapped[str] = mapped_column(String(40), default="DISCOVERED", index=True)
    tracked: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApplicationEvent(UUIDTimestampMixin, Base):
    __tablename__ = "application_events"
    application_id: Mapped[UUID] = mapped_column(ForeignKey("applications.id"), index=True)
    email_message_id: Mapped[UUID | None] = mapped_column(ForeignKey("email_messages.id"), unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    previous_status: Mapped[str | None] = mapped_column(String(40))
    new_status: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(40), default="user")


class AgentRun(UUIDTimestampMixin, Base):
    __tablename__ = "agent_runs"

    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    workflow_type: Mapped[str] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(40), index=True, default="PENDING")
    current_node: Mapped[str | None] = mapped_column(String(120))
    input: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class AgentRunEvent(UUIDTimestampMixin, Base):
    __tablename__ = "agent_run_events"
    __table_args__ = (UniqueConstraint("agent_run_id", "sequence_number"),)

    agent_run_id: Mapped[UUID] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    sequence_number: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AuditEvent(UUIDTimestampMixin, Base):
    __tablename__ = "audit_events"

    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    agent_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    action: Mapped[str] = mapped_column(String(120), index=True)
    resource_type: Mapped[str] = mapped_column(String(80))
    resource_id: Mapped[str | None] = mapped_column(String(100))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class SkillIndex(UUIDTimestampMixin, Base):
    __tablename__ = "skill_indexes"
    project_id: Mapped[UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    extractor: Mapped[str] = mapped_column(String(200))
    embedding_model: Mapped[str] = mapped_column(String(200))


class IndexedSkill(Base):
    __tablename__ = "indexed_skills"
    index_id: Mapped[UUID] = mapped_column(ForeignKey("skill_indexes.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
