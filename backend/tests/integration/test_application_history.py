"""Tests run inside a rolled-back transaction in the migrated local database."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.db.session import engine
from app.db.session import get_db
from app.api.deps import get_current_user_id
from app.db.models import ApplicationEvent, AuditEvent, Job, User
from app.main import app
from sqlalchemy import select

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_database_rejects_application_event_changes():
    user_id, job_id, app_id, event_id = (uuid4() for _ in range(4))
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("INSERT INTO users (id,email,password_hash) VALUES (:id,:email,'unused')"), {"id": user_id, "email": f"{user_id}@example.com"})
            connection.execute(text("INSERT INTO jobs (id,source,external_id,company,title,application_url,content_hash,active) VALUES (:id,'test',:external,'Test','Role','https://example.com',:hash,true)"), {"id": job_id, "external": str(job_id), "hash": "0" * 64})
            connection.execute(text("INSERT INTO applications (id,user_id,job_id,status) VALUES (:id,:user_id,:job_id,'DISCOVERED')"), {"id": app_id, "user_id": user_id, "job_id": job_id})
            connection.execute(text("INSERT INTO application_events (id,application_id,new_status,source) VALUES (:id,:app_id,'DISCOVERED','user')"), {"id": event_id, "app_id": app_id})
            for query in ("UPDATE application_events SET new_status='OFFER' WHERE id=:id", "DELETE FROM application_events WHERE id=:id"):
                savepoint = connection.begin_nested()
                with pytest.raises(DBAPIError, match="append-only"):
                    connection.execute(text(query), {"id": event_id})
                savepoint.rollback()
        finally:
            transaction.rollback()


def test_api_transition_and_audit_commit_together():
    user_id, job_id = uuid4(), uuid4()
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add(User(id=user_id, email=f"{user_id}@example.com", password_hash="unused"))
            session.add(Job(id=job_id, source="test", external_id=str(job_id), company="Test", title="Role", application_url="https://example.com", content_hash="0" * 64, active=True))
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: user_id
            client = TestClient(app)
            created = client.post("/api/v1/applications", json={"job_id": str(job_id)})
            assert created.status_code == 201
            app_id = created.json()["id"]
            assert client.patch(f"/api/v1/applications/{app_id}", json={"status": "SHORTLISTED"}).status_code == 200
            denied = client.patch(f"/api/v1/applications/{app_id}", json={"status": "APPLIED"})
            assert denied.status_code == 422
            assert client.patch(f"/api/v1/applications/{app_id}", json={"status": "APPLIED", "confirmed": True}).status_code == 200
            events = session.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app_id)).all()
            audits = session.scalars(select(AuditEvent).where(AuditEvent.resource_id == app_id)).all()
            assert len(events) == len(audits) == 3
            for stage in ["INTERVIEW", "ASSESSMENT", "INTERVIEW", "Team matching", "SELECTED"]:
                response = client.patch(f"/api/v1/applications/{app_id}", json={
                    "status": stage, "manual": True, "note": "Round update"})
                assert response.status_code == 200
            [tracked] = client.get("/api/v1/applications").json()
            assert tracked["status"] == "SELECTED"
            assert [e["stage"] for e in tracked["timeline"][:5]] == [
                "SELECTED", "Team matching", "INTERVIEW", "ASSESSMENT", "INTERVIEW"]
            assert tracked["timeline"][0]["details"] == ["Round update"]
            assert client.delete(f"/api/v1/applications/{app_id}").status_code == 204
            assert client.get("/api/v1/applications").json() == []
            assert client.post("/api/v1/applications", json={"job_id": str(job_id)}).json()["id"] == app_id
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
