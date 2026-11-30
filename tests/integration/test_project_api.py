import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import User
from app.db.session import engine, get_db
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires migrated local PostgreSQL")


def test_projects_and_evidence_are_user_scoped():
    owner, other = uuid4(), uuid4()
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            session.add_all([User(id=uid, email=f"{uid}@example.com", password_hash="unused") for uid in (owner, other)])
            session.flush()
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_current_user_id] = lambda: owner
            client = TestClient(app)
            response = client.post("/api/v1/projects", json={"title": "Project", "description": "Description"})
            assert response.status_code == 201
            project_id = response.json()["id"]
            evidence = client.post(f"/api/v1/projects/{project_id}/evidence", json={"text": "Built a service"})
            assert evidence.status_code == 201
            assert client.get(f"/api/v1/projects/{project_id}").json()["evidence"][0]["text"] == "Built a service"
            app.dependency_overrides[get_current_user_id] = lambda: other
            assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
            assert client.post(f"/api/v1/projects/{project_id}/evidence", json={"text": "Injected"}).status_code == 404
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
