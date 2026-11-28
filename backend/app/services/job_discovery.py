from uuid import UUID
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import AgentRun, AgentRunEvent, Job
from app.integrations.greenhouse.client import GreenhouseClient, NormalizedJob
from app.services.monitoring import checkpoint


def _upsert_job(db: Session, job: NormalizedJob) -> None:
    statement = insert(Job).values(**job.__dict__, active=True)
    statement = statement.on_conflict_do_update(
        index_elements=[Job.source, Job.external_id],
        set_={name: getattr(statement.excluded, name) for name in (
            "company", "title", "description", "location", "employment_type",
            "application_url", "posted_at", "content_hash", "active",
        )},
    )
    db.execute(statement)


def discover_greenhouse_boards(db: Session, run: AgentRun, board_tokens: list[str]) -> AgentRun:
    run.status = "RUNNING"
    run.current_node = "fetch_sources"
    run.started_at = datetime.now(UTC)
    client = GreenhouseClient()
    discovered = 0
    failures: list[str] = []
    try:
        for sequence, token in enumerate(board_tokens, start=1):
            checkpoint(db, run)
            try:
                jobs = client.list_jobs(token)
                with db.begin_nested():
                    for job in jobs:
                        _upsert_job(db, job)
                discovered += len(jobs)
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type="source_completed", payload={"source": "greenhouse", "board": token, "received": len(jobs)}))
            except Exception as error:
                failures.append(token)
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type="source_failed", payload={"source": "greenhouse", "board": token, "error": str(error)[:300]}))
        run.status = "COMPLETED" if not failures else "COMPLETED_WITH_ERRORS"
        run.current_node = "complete"
        run.completed_at = datetime.now(UTC)
        run.output = {"processed": discovered, "failed_boards": failures}
        checkpoint(db, run, lock=True)
    finally:
        client.close()
    db.commit()
    return run
