import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import Application, ApplicationEvent, EmailAccount, EmailApplicationLink, EmailMessage, Job, User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_manual_email_review_updates_status_once():
    user_id, other_id, job_id, app_id, account_id, message_id = (uuid4() for _ in range(6))
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add_all([User(id=uid, email=f"{uid}@example.com", password_hash="unused") for uid in (user_id, other_id)])
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            session.add(Application(id=app_id, user_id=user_id, job_id=job_id, status="APPLIED"))
            session.add(EmailAccount(id=account_id, user_id=user_id, email="demo@example.com", encrypted_refresh_token="unused", active=True, auto_sync=False))
            session.flush()
            session.add(EmailMessage(id=message_id, email_account_id=account_id, provider_message_id="abc", classification="UNCERTAIN"))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: other_id
            client = TestClient(app)
            assert client.post(f"/api/v1/email/reviews/{message_id}/confirm", json={"application_id": str(app_id), "status": "INTERVIEW"}).status_code == 404
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            assert client.post(f"/api/v1/email/reviews/{message_id}/confirm", json={"application_id": str(app_id), "status": "INTERVIEW"}).status_code == 200
            assert client.post(f"/api/v1/email/reviews/{message_id}/confirm", json={"application_id": str(app_id), "status": "INTERVIEW"}).status_code == 409
            assert session.get(Application, app_id).status == "INTERVIEW"
            assert len(session.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app_id)).all()) == 1
            assert len(session.scalars(select(EmailApplicationLink).where(EmailApplicationLink.email_message_id == message_id)).all()) == 1
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
