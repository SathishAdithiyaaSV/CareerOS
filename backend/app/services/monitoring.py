from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, AgentRunEvent, MonitoringControl


class WorkCancelled(Exception):
    pass


def ensure_enabled(db: Session, user_id) -> None:
    control = db.get(MonitoringControl, user_id)
    if control is None or not control.enabled:
        raise HTTPException(409, "Monitoring is stopped")


def checkpoint(db: Session, run: AgentRun, *, lock: bool = False) -> None:
    query = select(MonitoringControl.enabled, MonitoringControl.stopped_at).where(MonitoringControl.user_id == run.user_id)
    if lock:
        query = query.with_for_update()
    result = db.execute(query).one_or_none()
    if result is None or not result.enabled or (result.stopped_at is not None and run.created_at <= result.stopped_at):
        raise WorkCancelled()


def acknowledge_cancellation(db: Session, run_id) -> None:
    db.rollback()
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None or run.status != "PENDING":
        db.rollback()
        return
    run.status = "CANCELLED"
    run.current_node = "cancelled"
    run.completed_at = datetime.now(UTC)
    db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="cancellation_acknowledged", payload={}))
    db.commit()
