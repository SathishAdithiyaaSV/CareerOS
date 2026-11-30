from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import User, UserProfile, UserSkill
from app.db.session import get_db
from app.schemas.profile import ProfileResponse, ProfileUpdate

router = APIRouter(prefix="/profile", tags=["profile"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


def _response(db: Session, user_id: UUID) -> ProfileResponse:
    user = db.get(User, user_id)
    profile = db.get(UserProfile, user_id)
    skills = db.scalars(select(UserSkill).where(UserSkill.user_id == user_id).order_by(UserSkill.skill_name)).all()
    return ProfileResponse(
        email=user.email,
        name=user.name,
        resume_details=profile.resume_details,
        education=profile.education,
        experience=profile.experience,
        preferences=profile.preferences,
        graduation_year=profile.graduation_year,
        skills=[{"skill_name": item.skill_name, "proficiency": item.proficiency, "evidence": item.evidence} for item in skills],
    )


@router.get("", response_model=ProfileResponse)
def get_profile(user_id: CurrentUserId, db: Session = Depends(get_db)) -> ProfileResponse:
    return _response(db, user_id)


@router.put("", response_model=ProfileResponse)
def update_profile(payload: ProfileUpdate, user_id: CurrentUserId, db: Session = Depends(get_db)) -> ProfileResponse:
    profile = db.get(UserProfile, user_id)
    if "name" in payload.model_fields_set:
        db.get(User, user_id).name = payload.name
    for key in ("education", "experience", "preferences", "graduation_year"):
        if key in payload.model_fields_set:
            setattr(profile, key, getattr(payload, key))
    if "resume_details" in payload.model_fields_set:
        profile.resume_details = payload.resume_details.model_dump()
    if "skills" in payload.model_fields_set:
        db.execute(delete(UserSkill).where(UserSkill.user_id == user_id))
        db.add_all(UserSkill(user_id=user_id, **skill.model_dump()) for skill in payload.skills)
    db.commit()
    return _response(db, user_id)
