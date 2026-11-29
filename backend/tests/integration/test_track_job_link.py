import os
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.api import jobs
from app.api.deps import get_current_user_id
from app.db.models import Application, ApplicationEvent, User
from app.db.session import engine, get_db
from app.integrations.career_pages import normalized
from app.main import app


@pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires PostgreSQL")
def test_import_tracks_once_and_preserves_application_status(monkeypatch):
    key = str(uuid4())
    url = "https://careers.example.org/jobs/" + key
    posting = normalized("career_page", key, "Example", "Engineer", "Build", "Remote", url)
    monkeypatch.setattr(jobs, "import_link", lambda url: posting)
    with engine.connect() as conn, conn.begin() as transaction:
        with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
            user = User(email=key+"@example.org", password_hash="unused")
            db.add(user)
            db.flush()
            app.dependency_overrides[get_db] = lambda: db
            app.dependency_overrides[get_current_user_id] = lambda: user.id
            try:
                client = TestClient(app)
                first = client.post("/api/v1/jobs/track-link", json={"url": url})
                assert first.status_code == 200
                application = db.scalars(select(Application).where(Application.user_id == user.id)).one()
                assert application.status == "DISCOVERED"
                application.status = "INTERVIEW"
                db.commit()
                again = client.post("/api/v1/jobs/track-link", json={"url": url})
                assert again.json() == first.json()
                assert application.status == "INTERVIEW"
                events = db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == application.id)).all()
                assert len(events) == 1
            finally:
                app.dependency_overrides.clear()
        transaction.rollback()
