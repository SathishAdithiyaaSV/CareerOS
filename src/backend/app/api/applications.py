from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import Application, ApplicationEvent, AuditEvent, Job, EmailApplicationLink, EmailMessage
from app.db.session import get_db
from app.services.applications import transition

router = APIRouter(prefix="/applications", tags=["applications"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class CreateApplication(BaseModel):
    job_id: UUID


class TransitionRequest(BaseModel):
    status: str
    confirmed: bool = False
    manual: bool = False
    note: str | None = Field(default=None, max_length=2000)


class ApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    job_id: UUID
    status: str
    applied_at: datetime | None


class TimelineEntry(BaseModel):
    id: UUID
    stage: str | None
    source: str
    at: datetime
    subject: str | None = None
    sender: str | None = None
    details: list[str] = Field(default_factory=list)


class TrackedApplication(ApplicationResponse):
    company: str
    title: str
    timeline: list[TimelineEntry] = Field(default_factory=list)


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    previous_status: str | None
    new_status: str
    source: str
    created_at: datetime


def owned_application(db: Session, user_id: UUID, application_id: UUID) -> Application:
    application = db.scalar(select(Application).where(Application.id == application_id, Application.user_id == user_id, Application.tracked).with_for_update())
    if application is None:
        raise HTTPException(404, "Application not found")
    return application


@router.post("", response_model=ApplicationResponse, status_code=201)
def create(payload: CreateApplication, user_id: UserId, db: Session = Depends(get_db)):
    if db.get(Job, payload.job_id) is None:
        raise HTTPException(404, "Job not found")
    existing = db.scalar(select(Application).where(Application.user_id == user_id,
        Application.job_id == payload.job_id).with_for_update())
    if existing and not existing.tracked:
        existing.tracked = True
        db.commit()
        return existing
    application = Application(user_id=user_id, job_id=payload.job_id, status="DISCOVERED")
    db.add(application)
    try:
        db.flush()
        db.add(ApplicationEvent(application_id=application.id, new_status="DISCOVERED", source="user"))
        db.add(AuditEvent(user_id=user_id, action="application.created", resource_type="application", resource_id=str(application.id), details={"status": "DISCOVERED"}))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Application already exists")
    return application


@router.get("", response_model=list[TrackedApplication])
def list_applications(user_id: UserId, db: Session = Depends(get_db)):
    rows = db.execute(select(Application, Job).join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id, Application.tracked).order_by(Application.created_at.desc()))
    apps = {a.id: TrackedApplication(**ApplicationResponse.model_validate(a).model_dump(),
            title=j.title, company=j.company) for a, j in rows}
    if not apps:
        return []
    events = db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id.in_(apps)))
    email_stages = {}
    for event in events:
        if event.email_message_id:
            email_stages[event.email_message_id] = event.new_status
        else:
            apps[event.application_id].timeline.append(TimelineEntry(id=event.id, at=event.created_at,
                stage=event.new_status, source=event.source, details=[event.note] if event.note else []))
    messages = db.execute(select(EmailApplicationLink.application_id, EmailMessage)
        .join(EmailMessage, EmailMessage.id == EmailApplicationLink.email_message_id)
        .where(EmailApplicationLink.application_id.in_(apps)))
    for app_id, m in messages:
        apps[app_id].timeline.append(TimelineEntry(id=m.id, at=m.received_at or m.created_at,
            stage=email_stages.get(m.id), source="email", subject=m.subject, sender=m.sender,
            details=(m.extracted_data or {}).get("details", [])))
    for app in apps.values():
        app.timeline.sort(key=lambda entry: (entry.at, entry.id), reverse=True)
    return list(apps.values())


@router.delete("/{application_id}", status_code=204)
def untrack(application_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    application = owned_application(db, user_id, application_id)
    application.tracked = False
    db.commit()


@router.patch("/{application_id}", response_model=ApplicationResponse)
def update(application_id: UUID, payload: TransitionRequest, user_id: UserId, db: Session = Depends(get_db)):
    application = owned_application(db, user_id, application_id)
    try:
        if payload.manual:
            target = payload.status.strip()
            if not target or len(target) > 40 or not target.isprintable():
                raise ValueError("Enter a stage name between 1 and 40 characters")
            if target == "APPLIED" and not payload.confirmed:
                raise ValueError("Confirm the manual update to Applied")
            now = datetime.now(UTC)
            event = ApplicationEvent(application_id=application.id, previous_status=application.status,
                new_status=target, source="user", created_at=now, note=(payload.note or "").strip() or None)
            application.status = target
            if target == "APPLIED" and not application.applied_at:
                application.applied_at = now
        else:
            event = transition(application, payload.status, confirmed=payload.confirmed)
    except ValueError as error:
        raise HTTPException(422, str(error))
    db.add(event)
    db.add(AuditEvent(user_id=user_id, action="application.transition", resource_type="application", resource_id=str(application.id), details={"previous_status": event.previous_status, "new_status": event.new_status, "confirmed": payload.confirmed}))
    db.commit()
    return application


@router.get("/{application_id}/events", response_model=list[EventResponse])
def events(application_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    owned_application(db, user_id, application_id)
    return list(db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == application_id).order_by(ApplicationEvent.created_at, ApplicationEvent.id)))
