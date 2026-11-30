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


EMAIL_STAGES = {"interview": "INTERVIEW", "assessment": "ASSESSMENT", "confirmation": "APPLIED",
                "rejection": "REJECTED", "offer": "SELECTED", "selection": "SELECTED"}


def record_email_stage(db, application, message):
    from sqlalchemy import select
    data = message.extracted_data or {}
    stage = EMAIL_STAGES.get(data.get("event"))
    if not stage and data.get("event") == "other":
        stage = data.get("stage_name")
    if not stage:
        return
    db.flush()  # Include earlier messages from this sync even when session autoflush is disabled.
    when = message.received_at or message.created_at
    history = select(ApplicationEvent).where(ApplicationEvent.application_id == application.id)
    ordered = history.order_by(ApplicationEvent.created_at.desc(), ApplicationEvent.id.desc())
    previous = db.scalar(ordered.where(ApplicationEvent.created_at <= when).limit(1))
    latest = db.scalar(ordered.limit(1))
    db.add(ApplicationEvent(application_id=application.id, email_message_id=message.id, source="email",
                            created_at=when, previous_status=previous.new_status if previous else None, new_status=stage))
    if not latest or when >= latest.created_at:
        application.status = stage
    if stage == "APPLIED" and (not application.applied_at or when < application.applied_at):
        application.applied_at = when
