import os
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.api import github_auth
from app.core.config import get_settings
from app.db.models import GitHubConnection, User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_callback_consumes_state_and_encrypts_token(monkeypatch):
    from urllib.parse import parse_qs, urlparse
    user_id = uuid4()
    settings = get_settings().model_copy(update={"github_client_id": "test-client", "github_client_secret": "test-secret", "token_encryption_key": Fernet.generate_key().decode()})
    monkeypatch.setattr(github_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(github_auth, "exchange_code", lambda *args: ("test-access-token", 123, "test-user"))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            result = client.post("/api/v1/profile/github/connect")
            assert result.status_code == 200
            state = parse_qs(urlparse(result.json()["authorization_url"]).query)["state"][0]
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": "invalid"}).status_code == 400
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": state}).status_code == 200
            record = session.get(GitHubConnection, user_id)
            assert record.encrypted_token != "test-access-token"
            assert Fernet(settings.token_encryption_key.encode()).decrypt(record.encrypted_token.encode()) == b"test-access-token"
            assert client.get("/api/auth/github/callback", params={"code": "code", "state": state}).status_code == 400
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
