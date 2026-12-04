"""Bearer tokens: HS256 JWTs signed with JWT_SECRET (environment only, never logged)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"


class AuthNotConfigured(RuntimeError):
    """JWT_SECRET is not set, so no token can be issued or checked."""


class InvalidToken(Exception):
    """Missing, malformed, wrongly signed or expired."""


def secret() -> str:
    value = os.environ.get("JWT_SECRET", "")
    if not value:
        raise AuthNotConfigured("JWT_SECRET is not set")
    return value


def issue_token(user_id: str, ttl_minutes: int, now: datetime | None = None) -> str:
    issued = now or datetime.now(UTC)
    claims = {"sub": user_id, "iat": issued, "exp": issued + timedelta(minutes=ttl_minutes)}
    return jwt.encode(claims, secret(), algorithm=ALGORITHM)


def verify_token(token: str) -> str:
    """Return the user id the token was issued to."""
    try:
        claims = jwt.decode(token, secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError as exc:
        raise InvalidToken(type(exc).__name__) from exc
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise InvalidToken("no subject")
    return user_id
