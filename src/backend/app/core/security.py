"""Minimal password and signed-token helpers for local MVP authentication."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import get_settings


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        calculated = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(calculated.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_access_token(user_id: UUID, expires_minutes: int = 60) -> str:
    payload = {
        "sub": str(user_id),
        "exp": int((datetime.now(UTC) + timedelta(minutes=expires_minutes)).timestamp()),
    }
    encoded_payload = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(
        get_settings().secret_key.encode(), encoded_payload.encode(), hashlib.sha256
    ).digest()
    return f"v1.{encoded_payload}.{_b64(signature)}"


def decode_access_token(token: str) -> UUID:
    try:
        version, encoded_payload, encoded_signature = token.split(".", 2)
        if version != "v1":
            raise ValueError("Unsupported token version")
        expected = hmac.new(
            get_settings().secret_key.encode(), encoded_payload.encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _unb64(encoded_signature)):
            raise ValueError("Invalid signature")
        payload = json.loads(_unb64(encoded_payload))
        if int(payload["exp"]) <= int(datetime.now(UTC).timestamp()):
            raise ValueError("Expired token")
        return UUID(payload["sub"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
