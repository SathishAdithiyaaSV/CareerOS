from typing import Annotated
from uuid import UUID

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.dialects.postgresql import insert
from app.integrations.career_sources import import_link
from app.services.job_discovery import upsert_job
from app.db.models import Application, ApplicationEvent, AuditEvent

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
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


class JobLink(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@router.post("/track-link")
def track_link(payload: JobLink, user_id: CurrentUserId, db: Session = Depends(get_db)):
    url = payload.url.strip()
    job_id = db.scalar(select(Job.id).where(Job.application_url == url, Job.active.is_(True)).limit(1))
    if job_id is None:
        try:
            job = import_link(url)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except (httpx.HTTPError, OSError, KeyError, TypeError) as error:
            raise HTTPException(502, "Could not read this posting from the career site") from error
        job_id = upsert_job(db, job)
    statement = insert(Application).values(user_id=user_id, job_id=job_id, status="DISCOVERED")
    app_id = db.scalar(statement.on_conflict_do_nothing(index_elements=[Application.user_id, Application.job_id])
                       .returning(Application.id))
    if app_id:
        db.add(ApplicationEvent(application_id=app_id, new_status="DISCOVERED", source="user"))
        db.add(AuditEvent(user_id=user_id, action="application.created", resource_type="application",
                          resource_id=str(app_id), details={"source": "job_link"}))
    else:
        app_id = db.scalar(select(Application.id).where(Application.user_id == user_id, Application.job_id == job_id))
    db.execute(update(Application).where(Application.id == app_id, ~Application.tracked).values(tracked=True))
    db.commit()
    return {"application_id": app_id, "job_id": job_id}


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


@router.post("/{job_id}/interest", status_code=202)
def interested(job_id: UUID, user_id: CurrentUserId, db: Session = Depends(get_db)):
    from app.db.models import User, ResumeVersion
    from app.workers.tasks import prepare_opportunity
    from app.services.skill_matching import DRAFT_FORMAT
    from app.resume.tailored import profile_hash, profile_snapshot

    ensure_enabled(db, user_id)
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    stmt = insert(Application).values(user_id=user_id, job_id=job_id, status="DISCOVERED")
    app_id = db.scalar(stmt.on_conflict_do_nothing(index_elements=[Application.user_id, Application.job_id])
                       .returning(Application.id))
    if app_id:
        db.add(ApplicationEvent(application_id=app_id, new_status="DISCOVERED", source="user"))
    if not app_id:
        db.execute(update(Application).where(Application.job_id == job_id, Application.user_id == user_id,
                   ~Application.tracked).values(tracked=True))
    run = db.scalar(select(AgentRun).where(AgentRun.user_id == user_id,
        AgentRun.workflow_type == "opportunity_prep", AgentRun.input["job_id"].astext == str(job_id),
        AgentRun.status.in_(["PENDING", "RUNNING", "COMPLETED"])).order_by(AgentRun.created_at.desc()).limit(1))
    if run and (run.status in {"PENDING", "RUNNING"} or ((run.output or {}).get("draft_format") == DRAFT_FORMAT and run.output.get("profile_hash") == profile_hash(profile_snapshot(db, user)) and run.output.get("job_hash") == job.content_hash)):
        latest = db.scalar(select(ResumeVersion.id).where(ResumeVersion.user_id == user_id,
            ResumeVersion.job_id == job_id).order_by(ResumeVersion.version.desc()).limit(1))
        db.commit()
        return {"run_id": run.id, "resume_id": latest if run.status == "COMPLETED" else None}
    run = AgentRun(user_id=user_id, workflow_type="opportunity_prep", status="PENDING",
                   current_node="Application tracked", input={"job_id": str(job_id)})
    db.add(run)
    db.commit()
    try:
        prepare_opportunity.delay(str(run.id))
    except Exception:
        run.status, run.error = "FAILED", "Could not queue résumé preparation"
        db.commit()
        raise HTTPException(503, run.error)
    return {"run_id": run.id, "resume_id": None}
