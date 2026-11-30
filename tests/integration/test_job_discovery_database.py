"""PostgreSQL integration checks; set CAREEROS_INTEGRATION_TESTS=1 to run."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.db.models import AgentRun, AgentRunEvent, Job, MonitoringControl, User
from app.db.session import SessionLocal
from app.integrations.greenhouse.client import NormalizedJob
from app.workers.tasks import discover_jobs_task

pytestmark = pytest.mark.skipif(
    os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL"
)


def test_repeated_delivery_preserves_single_job_and_event(monkeypatch):
    user_id, run_id = uuid4(), uuid4()
    external_id = str(uuid4())
    job = NormalizedJob("greenhouse", external_id, "test", "Engineer", None, None, None,
                        "https://example.com/job", None, "0" * 64)
    monkeypatch.setattr("app.services.job_discovery.GreenhouseClient.list_jobs", lambda self, token: [job, job])
    with SessionLocal() as db:
        db.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
        db.flush()
        db.add(MonitoringControl(user_id=user_id, enabled=True))
        db.add(AgentRun(id=run_id, user_id=user_id, workflow_type="job_discovery", status="PENDING", input={"board_tokens": ["test"]}))
        db.commit()
    try:
        discover_jobs_task.run(str(run_id))
        discover_jobs_task.run(str(run_id))
        with SessionLocal() as db:
            assert db.get(AgentRun, run_id).status == "COMPLETED"
            assert len(db.scalars(select(Job).where(Job.external_id == external_id)).all()) == 1
            assert len(db.scalars(select(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id)).all()) == 1
    finally:
        with SessionLocal() as db:
            db.execute(delete(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id))
            db.execute(delete(AgentRun).where(AgentRun.id == run_id))
            db.execute(delete(Job).where(Job.external_id == external_id))
            db.execute(delete(MonitoringControl).where(MonitoringControl.user_id == user_id))
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
