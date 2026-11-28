from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, Job, UserProfile, UserSkill
from app.db.session import get_db
from app.schemas.jobs import DiscoveryResponse, GreenhouseDiscoveryRequest, JobResponse
from app.workers.tasks import discover_jobs_task
from app.services.matching import MatchResult, Requirements, evaluate
from app.services.monitoring import ensure_enabled

router = APIRouter(prefix="/jobs", tags=["jobs"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


@router.post("/discover", response_model=DiscoveryResponse, status_code=202)
def discover_jobs(payload: GreenhouseDiscoveryRequest, user_id: CurrentUserId, db: Session = Depends(get_db)) -> DiscoveryResponse:
    ensure_enabled(db, user_id)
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


@router.post("/{job_id}/evaluate", response_model=MatchResult)
def evaluate_job(job_id: UUID, requirements: Requirements, user_id: CurrentUserId, db: Session = Depends(get_db)) -> MatchResult:
    """Evaluate user-supplied requirements; this endpoint does not extract job text."""
    if db.get(Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    profile = db.get(UserProfile, user_id)
    skills = db.scalars(select(UserSkill.skill_name).where(UserSkill.user_id == user_id)).all()
    return evaluate(requirements, list(skills), profile.graduation_year if profile else None)
