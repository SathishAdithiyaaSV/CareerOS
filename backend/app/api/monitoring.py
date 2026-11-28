from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, AuditEvent, MonitoringControl
from app.db.session import get_db

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class MonitoringResponse(BaseModel):
    enabled: bool
    pending_runs: int


def response(db: Session, control: MonitoringControl) -> MonitoringResponse:
    pending = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.user_id == control.user_id, AgentRun.status.in_(["PENDING", "RUNNING"])))
    return MonitoringResponse(enabled=control.enabled, pending_runs=pending or 0)


@router.get("/config", response_model=MonitoringResponse)
def config(user_id: UserId, db: Session = Depends(get_db)):
    return response(db, db.get(MonitoringControl, user_id))


@router.post("/kill-switch", response_model=MonitoringResponse)
def stop(user_id: UserId, db: Session = Depends(get_db)):
    control = db.scalar(select(MonitoringControl).where(MonitoringControl.user_id == user_id).with_for_update())
    control.enabled = False
    control.stopped_at = datetime.now(UTC)
    db.add(AuditEvent(user_id=user_id, action="monitoring.stopped", resource_type="monitoring", resource_id=None, details={}))
    db.commit()
    return response(db, control)


@router.post("/resume", response_model=MonitoringResponse)
def resume(user_id: UserId, db: Session = Depends(get_db)):
    control = db.scalar(select(MonitoringControl).where(MonitoringControl.user_id == user_id).with_for_update())
    control.enabled = True
    db.add(AuditEvent(user_id=user_id, action="monitoring.resumed", resource_type="monitoring", resource_id=None, details={}))
    db.commit()
    return response(db, control)
