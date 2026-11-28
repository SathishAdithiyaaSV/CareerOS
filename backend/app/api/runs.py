from datetime import datetime
from typing import Any, Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, AgentRunEvent
from app.db.session import get_db

router = APIRouter(prefix="/runs", tags=["runs"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    sequence_number: int
    event_type: str
    payload: dict[str, Any]
    created_at: datetime


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    workflow_type: str
    status: str
    current_node: str | None
    output: dict[str, Any] | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error: str | None


class RunDetail(RunResponse):
    events: list[EventResponse]


@router.get("", response_model=list[RunResponse])
def list_runs(user_id: UserId, db: Session = Depends(get_db)):
    return list(db.scalars(select(AgentRun).where(AgentRun.user_id == user_id).order_by(AgentRun.created_at.desc()).limit(100)))


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id))
    if run is None:
        raise HTTPException(404, "Run not found")
    events = db.scalars(select(AgentRunEvent).where(AgentRunEvent.agent_run_id == run.id).order_by(AgentRunEvent.sequence_number)).all()
    return RunDetail(**RunResponse.model_validate(run).model_dump(), events=[EventResponse.model_validate(event) for event in events])
