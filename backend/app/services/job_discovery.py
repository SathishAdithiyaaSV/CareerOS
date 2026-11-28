from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, AgentRunEvent, Job
from app.integrations.greenhouse.client import GreenhouseClient, NormalizedJob


def _upsert_job(db: Session, job: NormalizedJob) -> bool:
    existing = db.scalar(select(Job).where(Job.source == job.source, Job.external_id == job.external_id))
    if existing is None:
        db.add(Job(**job.__dict__, active=True))
        return True
    existing.company = job.company
    existing.title = job.title
    existing.description = job.description
    existing.location = job.location
    existing.employment_type = job.employment_type
    existing.application_url = job.application_url
    existing.posted_at = job.posted_at
    existing.content_hash = job.content_hash
    existing.active = True
    return False


def discover_greenhouse_boards(db: Session, user_id: UUID, board_tokens: list[str]) -> AgentRun:
    run = AgentRun(user_id=user_id, workflow_type="job_discovery", status="RUNNING", current_node="fetch_sources")
    db.add(run)
    db.flush()
    client = GreenhouseClient()
    discovered = 0
    failures: list[str] = []
    try:
        for sequence, token in enumerate(board_tokens, start=1):
            try:
                jobs = client.list_jobs(token)
                created = sum(_upsert_job(db, job) for job in jobs)
                discovered += created
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type="source_completed", payload={"source": "greenhouse", "board": token, "received": len(jobs), "created": created}))
            except Exception as error:
                failures.append(token)
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type="source_failed", payload={"source": "greenhouse", "board": token, "error": str(error)[:300]}))
        run.status = "COMPLETED" if not failures else "COMPLETED_WITH_ERRORS"
        run.current_node = "complete"
        run.output = {"created": discovered, "failed_boards": failures}
    finally:
        client.close()
    db.commit()
    return run
