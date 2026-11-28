from uuid import UUID
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.models import AgentRun
from app.db.session import SessionLocal
from app.services.job_discovery import discover_greenhouse_boards
from app.workers.celery_app import celery_app


@celery_app.task(name="careeros.discover_jobs")
def discover_jobs_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        try:
            discover_greenhouse_boards(db, run, run.input["board_tokens"])
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            run.status = "FAILED"
            run.error = "Job discovery failed; inspect worker logs"
            db.commit()
            raise


@celery_app.task(name="careeros.recover_pending_discovery")
def recover_pending_discovery() -> int:
    """Republish older pending runs after a failed API-to-broker handoff.

    Duplicate delivery is safe: workers lock each run and check its status.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=2)
    with SessionLocal() as db:
        ids = list(db.scalars(select(AgentRun.id).where(
            AgentRun.workflow_type == "job_discovery", AgentRun.status == "PENDING",
            AgentRun.created_at < cutoff,
        ).limit(100)))
    for run_id in ids:
        discover_jobs_task.delay(str(run_id))
    return len(ids)
