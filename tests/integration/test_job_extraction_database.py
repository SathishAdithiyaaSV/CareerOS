import os
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, Job, JobExtraction, MonitoringControl, User
from app.db.session import engine
from app.integrations.gemini.job_requirements import ExtractedRequirements
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_extraction_is_user_scoped_and_duplicate_delivery_is_idempotent(monkeypatch):
    user_id, job_id, run_id = uuid4(), uuid4(), uuid4()
    result = ExtractedRequirements.model_validate({"requirements": [{"text": "Python", "category": "skill", "importance": "required", "evidence": "Use Python"}]})
    monkeypatch.setattr(tasks, "extract_requirements", lambda description: result)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", description="Use Python", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="job_requirements", status="PENDING", input={"job_id": str(job_id)}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.extract_job_requirements_task.run(str(run_id))
            tasks.extract_job_requirements_task.run(str(run_id))
            session.expire_all()
            assert session.get(AgentRun, run_id).status == "COMPLETED"
            records = session.scalars(select(JobExtraction).where(JobExtraction.user_id == user_id)).all()
            assert len(records) == 1
            assert records[0].requirements["requirements"][0]["evidence"] == "Use Python"
        finally:
            session.close()
            transaction.rollback()
