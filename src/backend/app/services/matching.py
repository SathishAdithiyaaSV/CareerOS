"""Deterministic decisions over explicitly supplied and verified facts."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Requirements(BaseModel):
    required_skills: list[str] = Field(default_factory=list)
    graduation_year_min: int | None = Field(default=None, ge=1900, le=2200)
    graduation_year_max: int | None = Field(default=None, ge=1900, le=2200)

    @model_validator(mode="after")
    def validate_years(self):
        if (self.graduation_year_min is not None and self.graduation_year_max is not None
                and self.graduation_year_min > self.graduation_year_max):
            raise ValueError("Graduation year minimum exceeds maximum")
        return self


class MatchResult(BaseModel):
    eligibility: Literal["ELIGIBLE", "INELIGIBLE", "UNKNOWN"]
    reasons: list[str]
    matched_skills: list[str]
    unverified_skills: list[str]
    skill_overlap: float | None


def evaluate(requirements: Requirements, candidate_skills: list[str], graduation_year: int | None) -> MatchResult:
    """Evaluate supplied constraints; missing skills are not evidence of ineligibility."""
    skills = {skill.strip().casefold() for skill in candidate_skills if skill.strip()}
    required = list(dict.fromkeys(skill.strip() for skill in requirements.required_skills if skill.strip()))
    matched = [skill for skill in required if skill.casefold() in skills]
    missing = [skill for skill in required if skill.casefold() not in skills]
    reasons: list[str] = []
    eligibility: Literal["ELIGIBLE", "INELIGIBLE", "UNKNOWN"] = "UNKNOWN"
    year_required = requirements.graduation_year_min is not None or requirements.graduation_year_max is not None
    if year_required and graduation_year is not None and (
        (requirements.graduation_year_min is not None and graduation_year < requirements.graduation_year_min)
        or (requirements.graduation_year_max is not None and graduation_year > requirements.graduation_year_max)
    ):
        eligibility = "INELIGIBLE"
        reasons.append("Graduation year falls outside the supplied mandatory range.")
    elif year_required and graduation_year is None:
        reasons.append("Graduation year is unknown.")
    else:
        reasons.append("Eligibility remains unknown until all mandatory criteria are verified.")
    if missing:
        reasons.append("Skills absent from the profile are unverified, not assumed absent.")
    return MatchResult(eligibility=eligibility, reasons=reasons, matched_skills=matched,
                       unverified_skills=missing, skill_overlap=len(matched) / len(required) if required else None)
