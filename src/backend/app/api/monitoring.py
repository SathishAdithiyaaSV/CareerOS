from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.career_sources import CATALOG
from app.api.deps import get_current_user_id
from app.db.models import AgentRun, AuditEvent, MonitoringControl
from app.db.session import get_db

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class MonitoringResponse(BaseModel):
    enabled: bool
    pending_runs: int
    job_boards: list[str]
    github_daily: bool


class MonitoringUpdate(BaseModel):
    catalog_enabled: bool | None = None
    job_boards: list[str] = Field(default_factory=list, max_length=20)
    github_daily: bool

    @field_validator("job_boards")
    @classmethod
    def validate_boards(cls, boards):
        import re
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", board) for board in boards):
            raise ValueError("Invalid Greenhouse board token")
        return list(dict.fromkeys(boards))


def response(db: Session, control: MonitoringControl) -> MonitoringResponse:
    pending = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.user_id == control.user_id, AgentRun.status.in_(["PENDING", "RUNNING"])))
    return MonitoringResponse(enabled=control.enabled, pending_runs=pending or 0, job_boards=control.job_boards, github_daily=control.github_daily)


@router.get("/config", response_model=MonitoringResponse)
def config(user_id: UserId, db: Session = Depends(get_db)):
    return response(db, db.get(MonitoringControl, user_id))


@router.patch("/config", response_model=MonitoringResponse)
def configure(payload: MonitoringUpdate, user_id: UserId, db: Session = Depends(get_db)):
    control = db.scalar(select(MonitoringControl).where(MonitoringControl.user_id == user_id).with_for_update())
    control.job_boards = (list(CATALOG) if payload.catalog_enabled else []) if payload.catalog_enabled is not None else payload.job_boards
    control.github_daily = payload.github_daily
    db.add(AuditEvent(user_id=user_id, action="monitoring.configured", resource_type="monitoring", resource_id=None, details={"job_board_count": len(payload.job_boards), "github_daily": payload.github_daily}))
    db.commit()
    return response(db, control)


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
