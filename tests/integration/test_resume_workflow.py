import os
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, Job, MonitoringControl, Project, ProjectEvidence, ResumeVersion, User
from app.db.session import engine
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1" or os.getenv("CAREEROS_COMPILER_TESTS") != "1", reason="requires PostgreSQL and compiler image")


def test_resume_generation_creates_version_from_saved_evidence(monkeypatch):
    user_id, job_id, project_id, evidence_id, run_id = (uuid4() for _ in range(5))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", name="Demo Candidate", password_hash="unused"))
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(Project(id=project_id, user_id=user_id, title="Project"))
            session.flush()
            session.add(ProjectEvidence(id=evidence_id, project_id=project_id, text="Built a service", source="user_confirmed"))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="resume_generation", status="PENDING", input={"job_id": str(job_id), "project_ids": [str(project_id)]}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.generate_resume_task.run(str(run_id))
            tasks.generate_resume_task.run(str(run_id))
            session.expire_all()
            assert session.get(AgentRun, run_id).status == "COMPLETED"
            resume = session.scalar(select(ResumeVersion).where(ResumeVersion.user_id == user_id))
            assert resume.version == 1
            assert resume.pdf.startswith(b"%PDF")
            assert resume.content["projects"][0]["bullets"][0]["evidence_refs"] == [str(evidence_id)]
        finally:
            session.close()
            transaction.rollback()
