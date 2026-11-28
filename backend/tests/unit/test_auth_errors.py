from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.api.auth import register
from app.core.security import decode_access_token
from app.schemas.auth import RegisterRequest


def test_duplicate_registration_rolls_back() -> None:
    db = MagicMock()
    db.flush.side_effect = IntegrityError("insert", {}, Exception("duplicate"))
    with pytest.raises(HTTPException) as error:
        register(RegisterRequest(email="test@example.com", password="long-enough-password"), db)
    assert error.value.status_code == 409
    db.rollback.assert_called_once()


def test_malformed_signature_returns_unauthorized() -> None:
    with pytest.raises(HTTPException) as error:
        decode_access_token("v1.abc.a")
    assert error.value.status_code == 401
