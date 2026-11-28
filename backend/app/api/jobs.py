from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import Job
from app.db.session import get_db
from app.schemas.jobs import DiscoveryResponse, GreenhouseDiscoveryRequest, JobResponse
from app.services.job_discovery import discover_greenhouse_boards

router = APIRouter(prefix="/jobs", tags=["jobs"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


@router.post("/discover", response_model=DiscoveryResponse)
def discover_jobs(payload: GreenhouseDiscoveryRequest, user_id: CurrentUserId, db: Session = Depends(get_db)) -> DiscoveryResponse:
    run = discover_greenhouse_boards(db, user_id, payload.board_tokens)
    return DiscoveryResponse(run_id=run.id, status=run.status, **run.output)


@router.get("", response_model=list[JobResponse])
def list_jobs(_: CurrentUserId, db: Session = Depends(get_db)) -> list[Job]:
    return list(db.scalars(select(Job).where(Job.active.is_(True)).order_by(Job.created_at.desc())))
