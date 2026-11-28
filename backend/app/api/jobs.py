from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, Job
from app.db.session import get_db
from app.schemas.jobs import DiscoveryResponse, GreenhouseDiscoveryRequest, JobResponse
from app.workers.tasks import discover_jobs_task

router = APIRouter(prefix="/jobs", tags=["jobs"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


@router.post("/discover", response_model=DiscoveryResponse, status_code=202)
def discover_jobs(payload: GreenhouseDiscoveryRequest, user_id: CurrentUserId, db: Session = Depends(get_db)) -> DiscoveryResponse:
    run = AgentRun(user_id=user_id, workflow_type="job_discovery", status="PENDING", input={"board_tokens": payload.board_tokens})
    db.add(run)
    db.commit()
    try:
        discover_jobs_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue job discovery"
        db.commit()
        raise HTTPException(503, "Job discovery queue unavailable")
    return DiscoveryResponse(run_id=run.id, status="PENDING")


@router.get("", response_model=list[JobResponse])
def list_jobs(_: CurrentUserId, db: Session = Depends(get_db)) -> list[Job]:
    return list(db.scalars(select(Job).where(Job.active.is_(True)).order_by(Job.created_at.desc())))
