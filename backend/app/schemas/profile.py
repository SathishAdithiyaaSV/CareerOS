from typing import Any

from pydantic import BaseModel, Field


class SkillInput(BaseModel):
    skill_name: str = Field(min_length=1, max_length=120)
    proficiency: str | None = Field(default=None, max_length=40)
    evidence: dict[str, Any] = Field(default_factory=dict)


class ResumeEntry(BaseModel):
    title: str = Field(default="", max_length=500)
    dates: str = Field(default="", max_length=120)
    subtitle: str = Field(default="", max_length=1000)
    detail: str = Field(default="", max_length=500)
    url: str = Field(default="", max_length=1000)
    bullets: list[str] = Field(default_factory=list, max_length=30)


class ResumeDetails(BaseModel):
    headline: str = Field(default="", max_length=500)
    phone: str = Field(default="", max_length=100)
    contact_email: str | None = Field(default=None, max_length=320)
    github_url: str = Field(default="", max_length=1000)
    linkedin_url: str = Field(default="", max_length=1000)
    coursework: str = Field(default="", max_length=3000)
    projects: list[ResumeEntry] = Field(default_factory=list, max_length=100)
    achievements: list[ResumeEntry] = Field(default_factory=list, max_length=100)
    leadership: list[ResumeEntry] = Field(default_factory=list, max_length=100)


class ProfileUpdate(BaseModel):
    resume_details: ResumeDetails = Field(default_factory=ResumeDetails)
    name: str | None = Field(default=None, max_length=255)
    education: dict[str, Any] = Field(default_factory=dict)
    experience: list[dict[str, Any]] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    graduation_year: int | None = Field(default=None, ge=1900, le=2200)
    skills: list[SkillInput] = Field(default_factory=list)


class ProfileResponse(ProfileUpdate):
    email: str
