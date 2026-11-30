import os
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.api import github_auth
from app.core.config import get_settings
from app.db.models import AgentRun, GitHubConnection, MonitoringControl, User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


@pytest.mark.parametrize("enabled", [True, False])
def test_callback_consumes_state_and_encrypts_token(monkeypatch, enabled):
    from urllib.parse import parse_qs, urlparse
    user_id = uuid4()
    settings = get_settings().model_copy(update={"github_client_id": "test-client", "github_client_secret": "test-secret", "token_encryption_key": Fernet.generate_key().decode()})
    monkeypatch.setattr(github_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(github_auth, "exchange_code", lambda *args: ("test-access-token", 123, "test-user"))
    queued = []
    monkeypatch.setattr(github_auth.scan_github_task, "delay", queued.append)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=enabled))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            result = client.post("/api/v1/profile/github/connect")
            assert result.status_code == 200
            state = parse_qs(urlparse(result.json()["authorization_url"]).query)["state"][0]
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": "invalid"}).status_code == 400
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": state}).status_code == 200
            assert len(queued) == int(enabled)
            if enabled:
                run = session.get(AgentRun, UUID(queued[0]))
                assert run.workflow_type == "github_scan" and run.user_id == user_id
                assert run.input == {"trigger": "github_connect", "github_user_id": 123}
            record = session.get(GitHubConnection, user_id)
            assert record.encrypted_token != "test-access-token"
            assert Fernet(settings.token_encryption_key.encode()).decrypt(record.encrypted_token.encode()) == b"test-access-token"
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": state}).status_code == 400
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
