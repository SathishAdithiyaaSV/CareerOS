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


@router.get("/{run_id}/live")
def live_run(run_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    from redis import RedisError
    from app.services.live_monitor import keys, store
    import json

    if not db.scalar(select(AgentRun.id).where(AgentRun.id == run_id, AgentRun.user_id == user_id)):
        raise HTTPException(404, "Run not found")
    summary_key, events_key = keys(run_id)
    try:
        with store().pipeline() as pipe:
            pipe.hgetall(summary_key)
            pipe.lrange(events_key, 0, 99)
            summary, events = pipe.execute()
    except RedisError:
        raise HTTPException(503, "Live telemetry is temporarily unavailable")
    return {"summary": summary, "events": [json.loads(entry) for entry in events]}


@router.get("/monitor/recent")
def monitor_runs(user_id: UserId, db: Session = Depends(get_db)):
    rows = db.execute(select(AgentRun.id, AgentRun.workflow_type, AgentRun.status,
        AgentRun.current_node, AgentRun.created_at).where(AgentRun.user_id == user_id)
        .order_by(AgentRun.status.in_(["PENDING", "RUNNING"]).desc(), AgentRun.created_at.desc()).limit(100))
    return [dict(row._mapping) for row in rows]
