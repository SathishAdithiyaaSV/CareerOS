import os
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import gmail_auth, github_auth
from app.api.deps import get_current_user_id
from app.core.config import get_settings
from app.db.models import EmailAccount, User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_gmail_oauth_uses_single_use_state_and_encrypted_refresh(monkeypatch):
    user_id = uuid4()
    key = Fernet.generate_key()
    settings = get_settings().model_copy(update={"google_client_id": "test", "google_client_secret": "test-secret", "token_encryption_key": key.decode()})
    monkeypatch.setattr(gmail_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(github_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(gmail_auth, "exchange_code", lambda *args: ("refresh", "demo@example.com"))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            result = client.post("/api/v1/email/connect")
            state = parse_qs(urlparse(result.json()["authorization_url"]).query)["state"][0]
            assert client.get("/api/auth/gmail/callback", params={"code": "test", "state": state}).status_code == 200
            account = session.query(EmailAccount).filter_by(user_id=user_id).one()
            assert account.encrypted_refresh_token != "refresh"
            assert Fernet(key).decrypt(account.encrypted_refresh_token.encode()) == b"refresh"
            assert not account.auto_sync
            assert client.get("/api/auth/gmail/callback", params={"code": "test", "state": state}).status_code == 400
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
