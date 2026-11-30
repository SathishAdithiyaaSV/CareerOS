import pytest
from app.integrations.gemini.email_event import EmailEvent, validate_event


def test_extraction_requires_verbatim_evidence_and_fields():
    text = "Acme invites you to interview for Engineer."
    result = EmailEvent(application_id=None, event="interview", company="Acme", role="Engineer", evidence="invites you to interview")
    assert validate_event(result, text, []) == {"application_id": None, "event": "interview", "company": "Acme", "role": "Engineer", "requisition_id": None}
    assert validate_event(result.model_copy(update={"company": "Other"}), text, [])["company"] is None
    with pytest.raises(ValueError):
        validate_event(result.model_copy(update={"evidence": "invented"}), text, [])
    with pytest.raises(ValueError):
        validate_event(result.model_copy(update={"application_id": "unknown"}), text, [])


def test_evidence_accepts_mail_line_wrapping():
    result = EmailEvent(application_id=None, event="interview", evidence="invite you to interview")
    assert validate_event(result, "We invite you\r\n  to interview tomorrow.", [])["event"] == "interview"


def test_only_verbatim_schedule_details_are_saved():
    event = EmailEvent(application_id=None, event="other", stage_name="Team matching",
                       evidence="Team matching begins", details=["Thursday at 10 AM IST", "Friday at noon"])
    data = validate_event(event, "Team matching begins Thursday at 10 AM IST.", [])
    assert data["stage_name"] == "Team matching"
    assert data["details"] == ["Thursday at 10 AM IST"]
