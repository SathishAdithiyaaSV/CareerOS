import os
from datetime import UTC, datetime
from uuid import uuid4
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.api import gmail_auth
from app.api.deps import get_current_user_id
from app.core.config import get_settings
from app.db.models import AgentRun, EmailAccount, EmailMessage, MonitoringControl, User
from app.db.session import engine, get_db
from app.main import app
from app.integrations.gmail.client import HistoryExpired, MessageMetadata
from app.workers import tasks

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_gmail_sync_deduplicates_and_commits_checkpoint(monkeypatch):
    user_id, account_id, run_id = uuid4(), uuid4(), uuid4()
    key = Fernet.generate_key()
    monkeypatch.setattr(tasks, "get_settings", lambda: get_settings().model_copy(update={"token_encryption_key": key.decode()}))
    class FakeGmail:
        def __init__(self, refresh):
            assert refresh == "refresh"
        def fetch_changes(self, checkpoint, started_at, on_step):
            on_step()
            return [MessageMetadata("abc123", "thread", "sender@example.com", "Interview", None)], "101", started_at, False
        def close(self):
            pass
    monkeypatch.setattr(tasks, "GmailClient", FakeGmail)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(EmailAccount(id=account_id, user_id=user_id, email="demo@example.com", encrypted_refresh_token=Fernet(key).encrypt(b"refresh").decode(), active=True, auto_sync=False, history_id="100", monitoring_started_at=datetime(2023, 1, 1, tzinfo=UTC)))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="gmail_sync", status="PENDING", input={}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.sync_gmail_task.run(str(run_id))
            tasks.sync_gmail_task.run(str(run_id))
            session.expire_all()
            assert session.get(EmailAccount, account_id).history_id == "101"
            messages = session.scalars(select(EmailMessage).where(EmailMessage.email_account_id == account_id)).all()
            assert len(messages) == 1 and messages[0].classification == "UNCERTAIN"
            assert session.get(AgentRun, run_id).output["messages_added"] == 1
        finally:
            session.close()
            transaction.rollback()


def test_expired_checkpoint_stops_automatic_sync_without_importing_history(monkeypatch):
    user_id, account_id, run_id = uuid4(), uuid4(), uuid4()
    key = Fernet.generate_key()
    monkeypatch.setattr(tasks, "get_settings", lambda: get_settings().model_copy(update={"token_encryption_key": key.decode()}))
    class ExpiredGmail:
        def __init__(self, refresh):
            pass
        def fetch_changes(self, checkpoint, started_at, on_step):
            raise HistoryExpired("expired")
        def close(self):
            pass
    monkeypatch.setattr(tasks, "GmailClient", ExpiredGmail)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(EmailAccount(id=account_id, user_id=user_id, email="demo@example.com", encrypted_refresh_token=Fernet(key).encrypt(b"refresh").decode(), active=True, auto_sync=True, history_id="100", monitoring_started_at=datetime(2023, 1, 1, tzinfo=UTC)))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="gmail_sync", status="PENDING", input={}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.sync_gmail_task.run(str(run_id))
            session.expire_all()
            account = session.get(EmailAccount, account_id)
            run = session.get(AgentRun, run_id)
            assert not account.auto_sync and account.history_id == "100"
            assert run.status == "FAILED" and "start from now" in run.error
            assert not session.scalars(select(EmailMessage).where(EmailMessage.email_account_id == account_id)).all()
        finally:
            session.close()
            transaction.rollback()


def test_repeated_sync_requests_reuse_pending_run(monkeypatch):
    user_id = uuid4()
    queued = []
    monkeypatch.setattr(gmail_auth.sync_gmail_task, "delay", lambda run_id: queued.append(run_id))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(EmailAccount(user_id=user_id, email="demo@example.com", encrypted_refresh_token="unused", active=True, auto_sync=False))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            first = client.post("/api/v1/email/sync")
            second = client.post("/api/v1/email/sync")
            assert first.status_code == second.status_code == 202
            assert first.json()["run_id"] == second.json()["run_id"]
            assert second.json()["reused"] is True
            assert queued == [first.json()["run_id"]]
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()


@pytest.mark.parametrize("category,consent,expected", [
    ("JOB_RELATED", True, "GEMINI_COMPLETE"),
    ("JOB_RELATED", False, "CONSENT_REQUIRED"),
    ("UNCERTAIN", True, "REVIEW"),
    ("JOB_RELATED", True, "GEMINI_FAILED"),
])
def test_local_classifier_gates_gemini_and_never_stores_body(monkeypatch, category, consent, expected):
    from app.services import email_classifier
    from app.integrations.gemini import email_event
    user_id, account_id, run_id = uuid4(), uuid4(), uuid4()
    key = Fernet.generate_key()
    calls = []
    monkeypatch.setattr(tasks, "get_settings", lambda: get_settings().model_copy(update={"token_encryption_key": key.decode()}))
    monkeypatch.setattr(email_classifier, "classify_email", lambda subject, body: email_classifier.Classification(category, "interview", .98))
    def extract(subject, body):
        calls.append(body)
        if expected == "GEMINI_FAILED":
            raise ValueError("provider failure with private details")
        return {"event": "interview"}
    monkeypatch.setattr(email_event, "extract_email_event", extract)
    class FakeGmail:
        def __init__(self, refresh): pass
        def fetch_changes(self, checkpoint, started_at, on_step):
            return [MessageMetadata("abc123", None, "sender@example.com", "Interview", None, "private email content")], "101", started_at, False
        def close(self): pass
    monkeypatch.setattr(tasks, "GmailClient", FakeGmail)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.flush()
            session.add(MonitoringControl(user_id=user_id, enabled=True))
            session.add(EmailAccount(id=account_id, user_id=user_id, email="demo@example.com", encrypted_refresh_token=Fernet(key).encrypt(b"refresh").decode(), active=True, cloud_analysis_enabled=consent, history_id="100", monitoring_started_at=datetime(2023, 1, 1, tzinfo=UTC)))
            session.add(AgentRun(id=run_id, user_id=user_id, workflow_type="gmail_sync", status="PENDING", input={}))
            session.flush()
            monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
            tasks.sync_gmail_task.run(str(run_id))
            session.expire_all()
            message = session.scalar(select(EmailMessage).where(EmailMessage.email_account_id == account_id))
            assert message.analysis_status == expected
            assert message.classification == "UNCERTAIN"
            assert len(calls) == (1 if expected in {"GEMINI_COMPLETE", "GEMINI_FAILED"} else 0)
            assert "private email content" not in str(message.extracted_data)
        finally:
            session.close()
            transaction.rollback()
