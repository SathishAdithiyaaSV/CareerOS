import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.db.models import AgentRun, AgentRunEvent, Job, MonitoringControl, User
from app.db.session import SessionLocal
from app.integrations.greenhouse.client import NormalizedJob
from app.workers.tasks import discover_jobs_task

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_stop_and_resume_during_fetch_prevents_later_writes(monkeypatch):
    user_id, run_id = uuid4(), uuid4()
    external_id = str(uuid4())
    with SessionLocal() as db:
        db.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
        db.flush()
        db.add(MonitoringControl(user_id=user_id, enabled=True))
        db.add(AgentRun(id=run_id, user_id=user_id, workflow_type="job_discovery", status="PENDING", input={"board_tokens": ["test"]}))
        db.commit()
    def fetch(self, token):
        with SessionLocal() as db:
            control = db.get(MonitoringControl, user_id)
            control.stopped_at = datetime.now(UTC)
            control.enabled = True  # Resume before the worker reaches its checkpoint.
            db.commit()
        return [NormalizedJob("greenhouse", external_id, "Test", "Role", None, None, None, "https://example.com", None, "0" * 64)]
    monkeypatch.setattr("app.services.job_discovery.GreenhouseClient.list_jobs", fetch)
    try:
        discover_jobs_task.run(str(run_id))
        with SessionLocal() as db:
            assert db.get(AgentRun, run_id).status == "CANCELLED"
            assert db.scalar(select(Job).where(Job.external_id == external_id)) is None
            event = db.scalar(select(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id))
            assert event.event_type == "cancellation_acknowledged"
    finally:
        with SessionLocal() as db:
            db.execute(delete(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id))
            db.execute(delete(AgentRun).where(AgentRun.id == run_id))
            db.execute(delete(MonitoringControl).where(MonitoringControl.user_id == user_id))
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
