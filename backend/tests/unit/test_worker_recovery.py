from datetime import UTC, datetime, timedelta
from uuid import uuid4
from unittest.mock import MagicMock

from app.workers import tasks


def test_recovery_republishes_pending_run_ids(monkeypatch):
    run_id = uuid4()
    db = MagicMock()
    db.scalars.return_value = iter([run_id])
    session = MagicMock()
    session.__enter__.return_value = db
    monkeypatch.setattr(tasks, "SessionLocal", lambda: session)
    publish = MagicMock()
    monkeypatch.setattr(tasks.discover_jobs_task, "delay", publish)

    assert tasks.recover_pending_discovery.run() == 1
    publish.assert_called_once_with(str(run_id))
