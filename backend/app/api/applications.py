from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import Application, ApplicationEvent, AuditEvent, Job
from app.db.session import get_db
from app.services.applications import transition

router = APIRouter(prefix="/applications", tags=["applications"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class CreateApplication(BaseModel):
    job_id: UUID


class TransitionRequest(BaseModel):
    status: str
    confirmed: bool = False


class ApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    job_id: UUID
    status: str
    applied_at: datetime | None


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    previous_status: str | None
    new_status: str
    source: str
    created_at: datetime


def owned_application(db: Session, user_id: UUID, application_id: UUID) -> Application:
    application = db.scalar(select(Application).where(Application.id == application_id, Application.user_id == user_id).with_for_update())
    if application is None:
        raise HTTPException(404, "Application not found")
    return application


@router.post("", response_model=ApplicationResponse, status_code=201)
def create(payload: CreateApplication, user_id: UserId, db: Session = Depends(get_db)):
    if db.get(Job, payload.job_id) is None:
        raise HTTPException(404, "Job not found")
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


@router.get("", response_model=list[ApplicationResponse])
def list_applications(user_id: UserId, db: Session = Depends(get_db)):
    return list(db.scalars(select(Application).where(Application.user_id == user_id).order_by(Application.created_at.desc())))


@router.patch("/{application_id}", response_model=ApplicationResponse)
def update(application_id: UUID, payload: TransitionRequest, user_id: UserId, db: Session = Depends(get_db)):
    application = owned_application(db, user_id, application_id)
    try:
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
