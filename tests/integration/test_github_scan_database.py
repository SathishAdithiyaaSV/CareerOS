import os
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.api import projects as projects_api
from app.api.deps import get_current_user_id
from app.core.config import get_settings
from app.db.models import AgentRun, AgentRunEvent, GitHubConnection, MonitoringControl, IndexedSkill, SkillIndex, Project, ProjectEvidence, Repository, User
from app.db.session import engine, get_db
from app.main import app
from app.integrations.github.client import RepositoryEvidence, RepositorySummary
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated PostgreSQL")


def test_scan_keeps_successful_repository_when_one_fails(monkeypatch):
    user_id, run_id = uuid4(), uuid4()
    key = Fernet.generate_key()
    settings = get_settings().model_copy(update={"token_encryption_key": key.decode()})
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)
    readme = ["source"]
    extractions = []
    def extract(kind, source):
        extractions.append(source)
        if readme[0] == "provider unavailable":
            raise RuntimeError("Gemini unavailable")
        return [("Python", source)]
    monkeypatch.setattr("app.services.skill_matching.extract_skills", extract)
    monkeypatch.setattr(tasks, "embed_texts", lambda texts: [[1.] + [0.] * 383 for _ in texts])
    class FakeClient:
        def __init__(self, token):
            assert token == "test-token"
        def list_owned_public_repositories(self, github_id):
            return [RepositorySummary(1, "alice", "good"), RepositorySummary(2, "alice", "bad")], False
        def fetch_evidence(self, owner, repo):
            if repo == "bad":
                raise RuntimeError("simulated failure")
            return RepositoryEvidence("alice/good", "description", "main", "README.md", "sha", readme[0])
        def close(self):
            pass
    monkeypatch.setattr(tasks, "GitHubClient", FakeClient)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(GitHubConnection(user_id=user_id, github_user_id=7, login="alice", encrypted_token=Fernet(key).encrypt(b"test-token").decode()))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="github_scan", status="PENDING", input={}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.scan_github_task.run(str(run_id))
            tasks.scan_github_task.run(str(run_id))
            session.expire_all()
            assert session.get(AgentRun, run_id).status == "COMPLETED_WITH_ERRORS"
            repositories = session.scalars(select(Repository).where(Repository.user_id == user_id)).all()
            assert len(repositories) == 1 and repositories[0].readme_sha == "sha"
            project = session.scalar(select(Project).where(Project.repository_id == repositories[0].id))
            assert project and project.title == "good"
            index_id = session.scalar(select(SkillIndex.id).where(SkillIndex.project_id == project.id))
            skill = session.get(IndexedSkill, (index_id, "Python"))
            assert len(skill.embedding) == 384 and "source" in skill.evidence
            assert session.get(AgentRun, run_id).output["indexed"] == 1
            assert not session.scalars(select(ProjectEvidence).where(ProjectEvidence.project_id == project.id)).all()
            events = session.scalars(select(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id)).all()
            assert len(events) == 2
            assert "test-token" not in str([event.payload for event in events])
            project.title = "User edited title"
            next_run = uuid4()
            session.add(AgentRun(id=next_run, user_id=user_id, workflow_type="github_scan", status="PENDING", input={}))
            session.flush()
            tasks.scan_github_task.run(str(next_run))
            session.expire_all()
            assert len(extractions) == 1
            assert session.get(Project, project.id).title == "User edited title"
            assert len(session.scalars(select(Project).where(Project.repository_id == repositories[0].id)).all()) == 1
            for content, expected_failures in [("provider unavailable", 1), ("updated README", 0)]:
                readme[0] = content
                run = AgentRun(user_id=user_id, workflow_type="github_scan", status="PENDING", input={})
                session.add(run)
                session.flush()
                tasks.scan_github_task.run(str(run.id))
                session.expire_all()
                assert run.output["index_failed"] == expected_failures
                assert session.get(Repository, repositories[0].id).readme_text == content
            assert len(extractions) == 3
            assert "updated README" in session.get(IndexedSkill, (index_id, "Python")).evidence
        finally:
            session.close()
            transaction.rollback()


def test_repeated_scan_requests_reuse_pending_run(monkeypatch):
    user_id = uuid4()
    queued = []
    monkeypatch.setattr(projects_api.scan_github_task, "delay", lambda run_id: queued.append(run_id))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(GitHubConnection(user_id=user_id, github_user_id=7, login="alice", encrypted_token="unused"))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            first = client.post("/api/v1/projects/scan")
            second = client.post("/api/v1/projects/scan")
            assert first.status_code == second.status_code == 202
            assert first.json()["run_id"] == second.json()["run_id"]
            assert second.json()["reused"] is True
            assert queued == [first.json()["run_id"]]
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
