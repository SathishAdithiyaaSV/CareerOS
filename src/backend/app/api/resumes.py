from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, Job, Project, ResumeVersion
from app.db.session import get_db
from app.workers.tasks import generate_resume_task
from app.services.monitoring import ensure_enabled

router = APIRouter(prefix="/resumes", tags=["resumes"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class GenerateRequest(BaseModel):
    project_ids: list[UUID] = Field(min_length=1, max_length=4)


class QueuedResponse(BaseModel):
    run_id: UUID
    status: str


class ResumeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    job_id: UUID
    version: int
    checksum: str


def owned_resume(db: Session, user_id: UUID, resume_id: UUID) -> ResumeVersion:
    resume = db.scalar(select(ResumeVersion).where(ResumeVersion.id == resume_id, ResumeVersion.user_id == user_id))
    if resume is None:
        raise HTTPException(404, "Resume not found")
    return resume


@router.post("/generate/{job_id}", response_model=QueuedResponse, status_code=202)
def generate(job_id: UUID, payload: GenerateRequest, user_id: UserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    if db.get(Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    ids = list(dict.fromkeys(payload.project_ids))
    projects = db.scalars(select(Project.id).where(Project.user_id == user_id, Project.id.in_(ids))).all()
    if len(projects) != len(ids):
        raise HTTPException(404, "Project not found")
    run = AgentRun(user_id=user_id, workflow_type="resume_generation", status="PENDING", input={"job_id": str(job_id), "project_ids": [str(item) for item in ids]})
    db.add(run)
    db.commit()
    try:
        generate_resume_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue resume generation"
        db.commit()
        raise HTTPException(503, "Resume generation queue unavailable")
    return QueuedResponse(run_id=run.id, status="PENDING")


@router.get("", response_model=list[ResumeResponse])
def list_resumes(user_id: UserId, db: Session = Depends(get_db)):
    return list(db.scalars(select(ResumeVersion).where(ResumeVersion.user_id == user_id).order_by(ResumeVersion.created_at.desc())))


@router.get("/{resume_id}/download")
def download(resume_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    return Response(content=owned_resume(db, user_id, resume_id).pdf, media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=resume.pdf"})


@router.get("/{resume_id}/source")
def source(resume_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    return Response(content=owned_resume(db, user_id, resume_id).tex, media_type="text/plain", headers={"Content-Disposition": "attachment; filename=resume.tex"})


class SourceEdit(BaseModel):
    tex: str = Field(min_length=1, max_length=128000)


def compiled_edit(payload):
    from app.resume.compiler import CompilationError, compile_source
    try:
        return compile_source(payload.tex)
    except CompilationError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/{resume_id}/preview")
def preview(resume_id: UUID, payload: SourceEdit, user_id: UserId, db: Session = Depends(get_db)):
    owned_resume(db, user_id, resume_id)
    return Response(compiled_edit(payload), media_type="application/pdf")


@router.post("/{resume_id}/versions", response_model=ResumeResponse)
def save_edit(resume_id: UUID, payload: SourceEdit, user_id: UserId, db: Session = Depends(get_db)):
    import hashlib
    from app.db.models import User
    parent = owned_resume(db, user_id, resume_id)
    pdf = compiled_edit(payload)
    db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    latest = db.scalar(select(ResumeVersion).where(ResumeVersion.user_id == user_id,
        ResumeVersion.job_id == parent.job_id).order_by(ResumeVersion.version.desc()).limit(1))
    if latest.id != parent.id:
        raise HTTPException(409, "A newer version exists. Reopen the editor to load it.")
    resume = ResumeVersion(user_id=user_id, job_id=parent.job_id, version=parent.version+1,
        tex=payload.tex, pdf=pdf, checksum=hashlib.sha256(pdf).hexdigest(),
        content={"edited_from": str(parent.id)})
    db.add(resume)
    db.commit()
    return resume
