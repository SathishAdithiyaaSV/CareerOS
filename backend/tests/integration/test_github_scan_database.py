import os
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AgentRun, AgentRunEvent, GitHubConnection, MonitoringControl, Repository, User
from app.db.session import engine
from app.integrations.github.client import RepositoryEvidence, RepositorySummary
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated PostgreSQL")


def test_scan_keeps_successful_repository_when_one_fails(monkeypatch):
    user_id, run_id = uuid4(), uuid4()
    key = Fernet.generate_key()
    settings = get_settings().model_copy(update={"token_encryption_key": key.decode()})
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)
    class FakeClient:
        def __init__(self, token):
            assert token == "test-token"
        def list_owned_public_repositories(self, github_id):
            return [RepositorySummary(1, "alice", "good"), RepositorySummary(2, "alice", "bad")], False
        def fetch_evidence(self, owner, repo):
            if repo == "bad":
                raise RuntimeError("simulated failure")
            return RepositoryEvidence("alice/good", "description", "main", "README.md", "sha", "source")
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
            events = session.scalars(select(AgentRunEvent).where(AgentRunEvent.agent_run_id == run_id)).all()
            assert len(events) == 2
            assert "test-token" not in str([event.payload for event in events])
        finally:
            session.close()
            transaction.rollback()
