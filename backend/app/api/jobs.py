from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, Job, JobExtraction, UserProfile, UserSkill
from app.db.session import get_db
from app.schemas.jobs import DiscoveryResponse, GreenhouseDiscoveryRequest, JobResponse
from app.workers.tasks import discover_jobs_task, extract_job_requirements_task, match_projects_task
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


@router.post("/{job_id}/extract", status_code=202)
def extract_job(job_id: UUID, user_id: CurrentUserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    job = db.get(Job, job_id)
    if not job or not job.description:
        raise HTTPException(404, "Job or description not found")
    run = AgentRun(user_id=user_id, workflow_type="job_requirements", status="PENDING", input={"job_id": str(job_id)})
    db.add(run)
    db.commit()
    try:
        extract_job_requirements_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue requirement extraction"
        db.commit()
        raise HTTPException(503, "Requirement extraction queue unavailable")
    return {"run_id": str(run.id), "status": "PENDING"}


@router.post("/{job_id}/projects", status_code=202)
def match_projects(job_id: UUID, user_id: CurrentUserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    job = db.get(Job, job_id)
    if not job or not job.description:
        raise HTTPException(404, "Job or description not found")
    run = AgentRun(user_id=user_id, workflow_type="project_matching", status="PENDING", input={"job_id": str(job_id)})
    db.add(run)
    db.commit()
    try:
        match_projects_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue project matching"
        db.commit()
        raise HTTPException(503, "Project matching queue unavailable")
    return {"run_id": str(run.id), "status": "PENDING"}


@router.get("/{job_id}/requirements")
def get_requirements(job_id: UUID, user_id: CurrentUserId, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    extraction = db.scalar(select(JobExtraction).where(JobExtraction.job_id == job_id, JobExtraction.user_id == user_id).order_by(JobExtraction.created_at.desc()).limit(1))
    if extraction is None:
        raise HTTPException(404, "No extraction found")
    return {"model": extraction.model, "source_hash": extraction.source_hash,
            "stale": extraction.source_hash != job.content_hash, "review_required": True,
            "requirements": extraction.requirements["requirements"]}


@router.post("/{job_id}/evaluate", response_model=MatchResult)
def evaluate_job(job_id: UUID, requirements: Requirements, user_id: CurrentUserId, db: Session = Depends(get_db)) -> MatchResult:
    """Evaluate user-supplied requirements; this endpoint does not extract job text."""
    if db.get(Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    profile = db.get(UserProfile, user_id)
    skills = db.scalars(select(UserSkill.skill_name).where(UserSkill.user_id == user_id)).all()
    return evaluate(requirements, list(skills), profile.graduation_year if profile else None)
