from typing import Any

from pydantic import BaseModel, Field


class SkillInput(BaseModel):
    skill_name: str = Field(min_length=1, max_length=120)
    proficiency: str | None = Field(default=None, max_length=40)
    evidence: dict[str, Any] = Field(default_factory=dict)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    education: dict[str, Any] = Field(default_factory=dict)
    experience: list[dict[str, Any]] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    graduation_year: int | None = Field(default=None, ge=1900, le=2200)
    skills: list[SkillInput] = Field(default_factory=list)


class ProfileResponse(ProfileUpdate):
    email: str
