import os
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import gmail_auth, github_auth
from app.api.deps import get_current_user_id
from app.core.config import get_settings
from app.db.models import EmailAccount, EmailMessage, MonitoringControl, User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_gmail_oauth_uses_single_use_state_and_encrypted_refresh(monkeypatch):
    user_id = uuid4()
    key = Fernet.generate_key()
    settings = get_settings().model_copy(update={"google_client_id": "test", "google_client_secret": "test-secret", "token_encryption_key": key.decode(), "google_redirect_uri": "http://localhost:8000/api/auth/gmail/callback"})
    monkeypatch.setattr(gmail_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(github_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(gmail_auth, "exchange_code", lambda *args: ("refresh", "demo@example.com", "123"))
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
            query = parse_qs(urlparse(result.json()["authorization_url"]).query)
            assert query["redirect_uri"] == ["http://localhost:8000/api/auth/gmail/callback"]
            state = query["state"][0]
            assert client.get("/api/auth/gmail/callback", params={"code": "test", "state": state}).status_code == 200
            account = session.query(EmailAccount).filter_by(user_id=user_id).one()
            assert account.encrypted_refresh_token != "refresh"
            assert Fernet(key).decrypt(account.encrypted_refresh_token.encode()) == b"refresh"
            assert not account.auto_sync
            assert account.history_id == "123" and account.monitoring_started_at is not None
            assert client.get("/api/auth/gmail/callback", params={"code": "test", "state": state}).status_code == 400
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()


def test_start_from_now_preserves_previously_stored_messages(monkeypatch):
    user_id, account_id, message_id = uuid4(), uuid4(), uuid4()
    key = Fernet.generate_key()
    settings = get_settings().model_copy(update={"token_encryption_key": key.decode()})
    monkeypatch.setattr(github_auth, "get_settings", lambda: settings)
    class FakeGmail:
        def __init__(self, refresh):
            assert refresh == "refresh"
        def current_checkpoint(self):
            return "300", datetime(2026, 1, 1, tzinfo=UTC)
        def close(self):
            pass
    monkeypatch.setattr(gmail_auth, "GmailClient", FakeGmail)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(EmailAccount(id=account_id, user_id=user_id, email="demo@example.com", encrypted_refresh_token=Fernet(key).encrypt(b"refresh").decode(), active=True, auto_sync=False, history_id="old"))
            session.flush()
            session.add(EmailMessage(id=message_id, email_account_id=account_id, provider_message_id="old-message", classification="UNCERTAIN"))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            response = TestClient(app).post("/api/v1/email/start-from-now")
            assert response.status_code == 200
            assert session.get(EmailAccount, account_id).history_id == "300"
            assert session.get(EmailMessage, message_id) is not None
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
