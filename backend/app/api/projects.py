from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import AuditEvent, Project, ProjectEvidence
from app.db.session import get_db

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
    created_at: datetime


class ProjectDetail(ProjectResponse):
    evidence: list[EvidenceResponse]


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
