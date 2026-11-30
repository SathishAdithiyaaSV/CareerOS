from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, AgentRunEvent, EmailAccount, MonitoringControl


class WorkCancelled(Exception):
    pass


def ensure_enabled(db: Session, user_id) -> None:
    control = db.get(MonitoringControl, user_id)
    if control is None or not control.enabled:
        raise HTTPException(409, "Monitoring is stopped")


def checkpoint(db: Session, run: AgentRun, *, lock: bool = False) -> None:
    query = select(MonitoringControl.enabled, MonitoringControl.stopped_at, MonitoringControl.job_boards, MonitoringControl.github_daily).where(MonitoringControl.user_id == run.user_id)
    if lock:
        query = query.with_for_update()
    result = db.execute(query).one_or_none()
    if result is None or not result.enabled or (result.stopped_at is not None and run.created_at <= result.stopped_at):
        raise WorkCancelled()
    if (run.input or {}).get("trigger") == "schedule":
        if run.workflow_type == "job_discovery" and (not result.job_boards or run.input.get("board_tokens") != result.job_boards):
            raise WorkCancelled()
        if run.workflow_type == "github_scan" and not result.github_daily:
            raise WorkCancelled()
        if run.workflow_type == "gmail_sync":
            enabled = db.scalar(select(EmailAccount.auto_sync).where(EmailAccount.user_id == run.user_id, EmailAccount.active.is_(True)))
            if not enabled:
                raise WorkCancelled()


def acknowledge_cancellation(db: Session, run_id) -> None:
    db.rollback()
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None or run.status not in {"PENDING", "RUNNING"}:
        db.rollback()
        return
    run.status = "CANCELLED"
    run.current_node = "cancelled"
    run.completed_at = datetime.now(UTC)
    db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="cancellation_acknowledged", payload={}))
    db.commit()
