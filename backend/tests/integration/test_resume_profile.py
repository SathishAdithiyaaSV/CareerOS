import os
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.api.profile import update_profile, get_profile
from app.db.models import User, UserProfile
from app.db.session import engine
from app.resume.tailored import profile_hash, profile_snapshot, render_tailored
from app.schemas.profile import ProfileUpdate


@pytest.mark.skipif(os.getenv("CAREEROS_INTEGRATION_TESTS") != "1", reason="requires PostgreSQL")
def test_profile_edit_changes_rendered_resume_and_cache_identity():
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            user, other = [User(email=f"{uuid4()}@example.org", name="Example", password_hash="unused") for _ in range(2)]
            db.add_all([user, other])
            db.flush()
            db.add_all([UserProfile(user_id=user.id), UserProfile(user_id=other.id)])
            db.flush()
            update_profile(ProfileUpdate(resume_details={"phone":"12345","contact_email":"resume@example.org"},
                                         experience=[{"title":"Example & Co","subtitle":"Engineer","bullets":["Built APIs."]}]), user.id, db)
            original = profile_snapshot(db, user)
            edited = get_profile(user.id,db).resume_details.model_copy(update={"phone":"98765"})
            update_profile(ProfileUpdate(resume_details=edited),user.id,db)
            current = profile_snapshot(db,user)
            tex = render_tailored(current,[])
            assert profile_hash(original) != profile_hash(current)
            assert "98765" in tex and "12345" not in tex and "resume@example.org" in tex
            assert r"Example \& Co" in tex and "Built APIs." in tex
            assert "98765" not in render_tailored(profile_snapshot(db,other),[])
            assert db.get(User,user.id).email != "resume@example.org"
        transaction.rollback()
