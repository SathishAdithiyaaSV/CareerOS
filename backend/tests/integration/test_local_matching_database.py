import os
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models import AgentRun, Job, MonitoringControl, Project, ProjectEvidence, User
from app.db.session import engine
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_local_vector_ranking_is_user_scoped(monkeypatch):
    monkeypatch.setattr("app.services.skill_matching.extract_skills", lambda kind, source: [("Python", source)])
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
    monkeypatch.setattr("app.services.skill_matching.extract_skills", lambda kind, source: [("Python", source)])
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


def test_skill_coverage_cache_and_source_change(monkeypatch):
    from app.services import skill_matching as matching
    from app.db.models import IndexedSkill, SkillIndex
    from sqlalchemy import select
    calls = []
    def extract(kind, source):
        calls.append((kind, source))
        return [(skill, source) for skill in ("Python", "SQL", "PostgreSQL", "Go") if skill in source]
    def encode(skills):
        return [[float(i == {"Python": 0, "SQL": 1, "PostgreSQL": 1, "Go": 2}[skill])
                for i in range(384)] for skill in skills]
    monkeypatch.setattr(matching, "extract_skills", extract)
    with engine.connect() as conn:
        tx = conn.begin()
        with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
            user = User(email=f"{uuid4()}@example.org", password_hash="unused")
            job = Job(source="test", external_id=str(uuid4()), company="Jobs", title="Engineer",
                      application_url="https://example.org/job", content_hash="0"*64)
            db.add_all([user, job])
            db.flush()
            broad = Project(user_id=user.id, title="Service", description="Used Python and SQL.")
            narrow = Project(user_id=user.id, title="Database", description="Used SQL and PostgreSQL.")
            db.add_all([broad, narrow]); db.flush()
            def rank():
                return matching.rank_projects(db, user.id, job, "Needs Python and SQL.", encode)
            first = rank()
            assert [(p["title"], p["similarity"]) for p in first] == [("Service", 1.0), ("Database", 0.5)]
            assert first[0]["passages"] == [broad.description]
            db.commit()
            assert rank() == first and len(calls) == 3
            broad.description = "Used Go."
            assert [p["title"] for p in rank()] == ["Database"]
            nearest = matching.rank_projects(db, user.id, job, "Needs Python and SQL.", encode, include_nearest=True)
            assert [p["title"] for p in nearest] == ["Database", "Service"]
            assert nearest[1]["matched_skills"] == []
            assert nearest[1]["passages"] == ["Used Go."]
            assert len(calls) == 4
            assert db.scalars(select(IndexedSkill.name).join(SkillIndex)
                              .where(SkillIndex.project_id == broad.id)).all() == ["Go"]
        tx.rollback()
