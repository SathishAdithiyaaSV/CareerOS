from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services.monitoring import WorkCancelled, checkpoint


def test_removed_scheduled_board_cancels_pending_run():
    db = MagicMock()
    db.execute.return_value.one_or_none.return_value = SimpleNamespace(enabled=True, stopped_at=None, job_boards=[], github_daily=False)
    run = SimpleNamespace(user_id=uuid4(), created_at=datetime.now(UTC), workflow_type="job_discovery", input={"trigger": "schedule", "board_tokens": ["acme"]})
    with pytest.raises(WorkCancelled):
        checkpoint(db, run)


def test_user_requested_run_does_not_require_schedule_opt_in():
    db = MagicMock()
    db.execute.return_value.one_or_none.return_value = SimpleNamespace(enabled=True, stopped_at=None, job_boards=[], github_daily=False)
    run = SimpleNamespace(user_id=uuid4(), created_at=datetime.now(UTC), workflow_type="job_discovery", input={"board_tokens": ["acme"]})
    checkpoint(db, run)
