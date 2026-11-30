from pydantic import BaseModel, Field


class ResumeBullet(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    evidence_refs: list[str] = Field(min_length=1)


class ResumeProject(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    bullets: list[ResumeBullet] = Field(max_length=10)


class ResumeContent(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    projects: list[ResumeProject] = Field(max_length=10)
