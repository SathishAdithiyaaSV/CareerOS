"""Tests run inside a rolled-back transaction in the migrated local database."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import engine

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
