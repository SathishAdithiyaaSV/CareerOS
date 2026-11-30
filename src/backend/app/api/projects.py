from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AgentRun, AuditEvent, GitHubConnection, MonitoringControl, Project, ProjectEvidence, Repository
from app.db.session import get_db
from app.workers.tasks import analyze_project_task, scan_github_task
from app.services.monitoring import ensure_enabled

router = APIRouter(prefix="/projects", tags=["projects"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class ProjectInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)


class EvidenceInput(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    text: str
    source: str
    created_at: datetime


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    description: str | None
    repository_id: UUID | None
    created_at: datetime


class ProjectDetail(ProjectResponse):
    evidence: list[EvidenceResponse]


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    full_name: str
    description: str | None
    default_branch: str
    readme_path: str | None
    readme_sha: str | None
    readme_text: str | None
    last_scanned_at: datetime


@router.post("/scan", status_code=202)
def scan(user_id: UserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    enabled = db.scalar(select(MonitoringControl.enabled).where(MonitoringControl.user_id == user_id).with_for_update())
    if not enabled:
        raise HTTPException(409, "Monitoring is stopped")
    if not db.get(GitHubConnection, user_id):
        raise HTTPException(409, "Connect GitHub before scanning")
    existing = db.scalar(select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.workflow_type == "github_scan", AgentRun.status.in_(["PENDING", "RUNNING"])).order_by(AgentRun.created_at).limit(1))
    if existing:
        result = {"run_id": str(existing.id), "status": existing.status, "reused": True}
        db.commit()
        return result
    run = AgentRun(user_id=user_id, workflow_type="github_scan", status="PENDING", input={})
    db.add(run)
    db.commit()
    try:
        scan_github_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue GitHub scan"
        db.commit()
        raise HTTPException(503, "GitHub scan queue unavailable")
    return {"run_id": str(run.id), "status": "PENDING", "reused": False}


@router.get("/repositories", response_model=list[RepositoryResponse])
def repositories(user_id: UserId, db: Session = Depends(get_db)):
    return list(db.scalars(select(Repository).where(Repository.user_id == user_id).order_by(Repository.full_name)))


@router.post("/repositories/{repository_id}/analyze", status_code=202)
def analyze(repository_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    repo = db.scalar(select(Repository).where(Repository.id == repository_id, Repository.user_id == user_id))
    if not repo or not repo.readme_text:
        raise HTTPException(404, "Repository or README not found")
    run = AgentRun(user_id=user_id, workflow_type="project_analysis", status="PENDING", input={"repository_id": str(repo.id)})
    db.add(run)
    db.commit()
    try:
        analyze_project_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue project analysis"
        db.commit()
        raise HTTPException(503, "Project analysis queue unavailable")
    return {"run_id": str(run.id), "status": "PENDING"}


def owned_project(db: Session, user_id: UUID, project_id: UUID) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user_id))
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


@router.post("", response_model=ProjectResponse, status_code=201)
def create_project(payload: ProjectInput, user_id: UserId, db: Session = Depends(get_db)):
    project = Project(user_id=user_id, **payload.model_dump())
    db.add(project)
    db.flush()
    db.add(AuditEvent(user_id=user_id, action="project.created", resource_type="project", resource_id=str(project.id), details={}))
    db.commit()
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(user_id: UserId, db: Session = Depends(get_db)):
    return list(db.scalars(select(Project).where(Project.user_id == user_id).order_by(Project.created_at.desc())))


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    project = owned_project(db, user_id, project_id)
    evidence = db.scalars(select(ProjectEvidence).where(ProjectEvidence.project_id == project.id).order_by(ProjectEvidence.created_at)).all()
    return ProjectDetail(**ProjectResponse.model_validate(project).model_dump(), evidence=[EvidenceResponse.model_validate(item) for item in evidence])


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(project_id: UUID, payload: ProjectInput, user_id: UserId, db: Session = Depends(get_db)):
    project = owned_project(db, user_id, project_id)
    project.title, project.description = payload.title, payload.description
    db.add(AuditEvent(user_id=user_id, action="project.updated", resource_type="project", resource_id=str(project.id), details={}))
    db.commit()
    return project


@router.post("/{project_id}/evidence", response_model=EvidenceResponse, status_code=201)
def add_evidence(project_id: UUID, payload: EvidenceInput, user_id: UserId, db: Session = Depends(get_db)):
    project = owned_project(db, user_id, project_id)
    evidence = ProjectEvidence(project_id=project.id, text=payload.text, source="user_confirmed")
    db.add(evidence)
    db.flush()
    db.add(AuditEvent(user_id=user_id, action="project.evidence_added", resource_type="project", resource_id=str(project.id), details={"evidence_id": str(evidence.id)}))
    db.commit()
    return evidence
