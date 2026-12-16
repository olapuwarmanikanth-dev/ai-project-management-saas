"""Password hashing (argon2id), short-lived JWTs with server-side revocation, opaque tokens."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: int, org_id: int, token_version: int) -> tuple[str, int]:
    """Names the user, the active organisation and the user's token version. The role is
    re-read from the membership on every request; bumping token_version revokes the token."""
    s = get_settings()
    expires = timedelta(minutes=s.jwt_expire_minutes)
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org": org_id,
        "tv": token_version,
        "iat": now,
        "exp": now + expires,
    }
    token = jwt.encode(payload, s.jwt_secret.get_secret_value(), algorithm=s.jwt_algorithm)
    return token, int(expires.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    s = get_settings()
    decoded: dict[str, Any] = jwt.decode(
        token,
        s.jwt_secret.get_secret_value(),
        algorithms=[s.jwt_algorithm],
        options={"require": ["exp", "sub", "org", "tv"]},
    )
    return decoded


def new_opaque_token() -> tuple[str, str]:
    """A URL-safe token for the user and its sha256 for the database (the token is not stored)."""
    token = secrets.token_urlsafe(32)
    return token, sha256(token)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
