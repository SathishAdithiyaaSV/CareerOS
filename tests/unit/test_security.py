from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.security import create_access_token, decode_access_token, hash_password, verify_password


def test_password_hash_is_salted_and_verifiable() -> None:
    encoded = hash_password("a-long-enough-password")

    assert encoded != "a-long-enough-password"
    assert verify_password("a-long-enough-password", encoded)
    assert not verify_password("wrong-password", encoded)


def test_access_token_round_trips_user_identity() -> None:
    user_id = uuid4()

    assert decode_access_token(create_access_token(user_id)) == user_id


def test_invalid_token_is_rejected() -> None:
    with pytest.raises(HTTPException) as error:
        decode_access_token("not-a-token")

    assert error.value.status_code == 401
