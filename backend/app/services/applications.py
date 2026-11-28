from datetime import UTC, datetime

from app.db.models import Application, ApplicationEvent

TRANSITIONS = {
    "DISCOVERED": {"SHORTLISTED", "WITHDRAWN", "EXPIRED"},
    "SHORTLISTED": {"RESUME_READY", "APPLIED", "WITHDRAWN", "ON_HOLD", "EXPIRED"},
    "RESUME_READY": {"APPLIED", "WITHDRAWN", "ON_HOLD", "EXPIRED"},
    "APPLIED": {"ASSESSMENT", "INTERVIEW", "OFFER", "REJECTED", "WITHDRAWN", "ON_HOLD"},
    "ASSESSMENT": {"INTERVIEW", "OFFER", "REJECTED", "WITHDRAWN", "ON_HOLD"},
    "INTERVIEW": {"OFFER", "REJECTED", "WITHDRAWN", "ON_HOLD"},
    "OFFER": {"ACCEPTED", "REJECTED", "WITHDRAWN"},
    "ON_HOLD": {"SHORTLISTED", "RESUME_READY", "WITHDRAWN"},
}


def transition(application: Application, target: str, *, confirmed: bool = False) -> ApplicationEvent:
    previous = application.status
    if target not in TRANSITIONS.get(previous, set()):
        raise ValueError("Invalid application transition")
    if target == "APPLIED" and not confirmed:
        raise ValueError("Explicit confirmation is required to record an application")
    application.status = target
    if target == "APPLIED":
        application.applied_at = datetime.now(UTC)
    return ApplicationEvent(application_id=application.id, previous_status=previous, new_status=target, source="user")
