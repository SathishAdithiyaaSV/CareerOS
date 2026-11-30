from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.integrations.career_sources import CATALOG


class GreenhouseDiscoveryRequest(BaseModel):
    board_tokens: list[str] = Field(default_factory=lambda: list(CATALOG), min_length=1, max_length=20)


class DiscoveryResponse(BaseModel):
    run_id: UUID
    status: str
    processed: int = 0
    failed_boards: list[str] = Field(default_factory=list)


class JobResponse(BaseModel):
    id: UUID
    company: str
    title: str
    description: str | None
    location: str | None
    application_url: str
    posted_at: datetime | None
    source: str
