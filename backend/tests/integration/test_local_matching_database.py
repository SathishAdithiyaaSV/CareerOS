import os
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models import AgentRun, Job, MonitoringControl, Project, ProjectEvidence, User
from app.db.session import engine
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_local_vector_ranking_is_user_scoped(monkeypatch):
    user_id, other_id, job_id, project_id, other_project_id, run_id = (uuid4() for _ in range(6))
    vector = [1.0] + [0.0] * 383
    monkeypatch.setattr(tasks, "embed_texts", lambda texts: [vector for _ in texts])
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add_all([User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"), User(id=other_id, email=f"{other_id}@example.com", password_hash="unused")])
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", description="Python backend", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add_all([Project(id=project_id, user_id=user_id, title="Own"), Project(id=other_project_id, user_id=other_id, title="Other")])
            session.flush()
            session.add_all([ProjectEvidence(project_id=project_id, text="Built a Python service", source="user_confirmed"), ProjectEvidence(project_id=other_project_id, text="Other user's fact", source="user_confirmed")])
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="project_matching", status="PENDING", input={"job_id": str(job_id)}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.match_projects_task.run(str(run_id))
            session.expire_all()
            run = session.get(AgentRun, run_id)
            assert run.status == "COMPLETED"
            assert [item["project_id"] for item in run.output["projects"]] == [str(project_id)]
            assert run.output["projects"][0]["similarity"] == 1.0
        finally:
            session.close()
            transaction.rollback()


@pytest.mark.skipif(os.getenv("CAREEROS_MODEL_TESTS") != "1", reason="requires cached local model")
def test_real_model_and_pgvector_work_together(monkeypatch):
    user_id, job_id, project_id, run_id = (uuid4() for _ in range(4))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", description="Build Python APIs", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(Project(id=project_id, user_id=user_id, title="Backend"))
            session.flush()
            session.add(ProjectEvidence(project_id=project_id, text="Built Python APIs", source="user_confirmed"))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="project_matching", status="PENDING", input={"job_id": str(job_id)}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.match_projects_task.run(str(run_id))
            session.expire_all()
            run = session.get(AgentRun, run_id)
            assert run.status == "COMPLETED"
            assert run.output["projects"][0]["project_id"] == str(project_id)
            assert run.output["projects"][0]["similarity"] > 0.3
        finally:
            session.close()
            transaction.rollback()
