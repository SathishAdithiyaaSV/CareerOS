from uuid import uuid4

import pytest
from app.db.models import Application
from app.services.applications import transition


def test_application_requires_confirmation():
    application = Application(id=uuid4(), status="SHORTLISTED")
    with pytest.raises(ValueError, match="confirmation"):
        transition(application, "APPLIED")
    assert application.status == "SHORTLISTED"
    event = transition(application, "APPLIED", confirmed=True)
    assert event.previous_status == "SHORTLISTED"
    assert application.applied_at is not None


def test_invalid_transition_does_not_change_status():
    application = Application(id=uuid4(), status="DISCOVERED")
    with pytest.raises(ValueError, match="Invalid"):
        transition(application, "OFFER", confirmed=True)
    assert application.status == "DISCOVERED"
