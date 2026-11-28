import pytest
from app.integrations.gemini.email_event import EmailEvent, validate_event


def test_extraction_requires_verbatim_evidence_and_fields():
    text = "Acme invites you to interview for Engineer."
    result = EmailEvent(application_id=None, event="interview", company="Acme", role="Engineer", evidence="invites you to interview")
    assert validate_event(result, text, []) == {"application_id": None, "event": "interview", "company": "Acme", "role": "Engineer", "requisition_id": None}
    with pytest.raises(ValueError):
        validate_event(result.model_copy(update={"company": "Other"}), text, [])
    with pytest.raises(ValueError):
        validate_event(result.model_copy(update={"evidence": "invented"}), text, [])
    with pytest.raises(ValueError):
        validate_event(result.model_copy(update={"application_id": "unknown"}), text, [])
