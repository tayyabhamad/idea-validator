"""Request guards: rate limits, the bearer token, and ownership of runs and ideas."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Path, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ivcommon.clients import ServiceError

from . import limits, store, upstream
from .auth import InvalidToken, verify_token
from .config import config
from .schemas import ID_PATTERN

_bearer = HTTPBearer(auto_error=False, description="The token returned by /auth/login")

RunId = Annotated[str, Path(pattern=ID_PATTERN)]
IdeaId = Annotated[str, Path(pattern=ID_PATTERN)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


async def ip_guard(request: Request) -> None:
    """General limit per client address. Runs first, so bad tokens and login attempts are counted too."""
    rules = config()
    address = limits.client_ip(request, rules.trusted_proxy_hops)
    await limits.enforce(store.client(), "general", "ip", address, rules.general.per_ip, rules.general.window_seconds)


async def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    _: Annotated[None, Depends(ip_guard)],
) -> str:
    """The user id of a valid `Authorization: Bearer` token, after the general limit per user."""
    if credentials is None:
        raise _unauthorized("missing bearer token")
    try:
        user_id = verify_token(credentials.credentials)
    except InvalidToken as exc:
        raise _unauthorized("invalid or expired token") from exc
    rules = config()
    await limits.enforce(store.client(), "general", "user", user_id, rules.general.per_user, rules.general.window_seconds)
    return user_id


async def run_starter(request: Request, user_id: Annotated[str, Depends(current_user)]) -> str:
    """The stricter limit for starting a run, per user and per client address. A run costs money."""
    rules = config()
    address = limits.client_ip(request, rules.trusted_proxy_hops)
    await limits.enforce(store.client(), "runs", "user", user_id, rules.runs.per_user, rules.runs.window_seconds)
    await limits.enforce(store.client(), "runs", "ip", address, rules.runs.per_ip, rules.runs.window_seconds)
    return user_id


async def _owned(kind: str, path: str, user_id: str) -> dict[str, Any]:
    """Fetch a record from profile. Missing and somebody else's look the same: 404."""
    missing = HTTPException(status_code=404, detail=f"{kind} not found")
    try:
        record = await upstream.profile("GET", path)
    except ServiceError as exc:
        if exc.status == 404:
            raise missing from exc
        raise
    if not isinstance(record, dict) or record.get("user_id") != user_id:
        raise missing
    return record


async def owned_run(run_id: RunId, user_id: Annotated[str, Depends(current_user)]) -> dict[str, Any]:
    return await _owned("run", f"/runs/{run_id}", user_id)


async def owned_idea(idea_id: IdeaId, user_id: Annotated[str, Depends(current_user)]) -> dict[str, Any]:
    return await _owned("idea", f"/ideas/{idea_id}", user_id)


async def idea_of(idea_id: str, user_id: str) -> dict[str, Any]:
    """Ownership check for an idea id that arrives in a body or a query instead of the path."""
    return await _owned("idea", f"/ideas/{idea_id}", user_id)


User = Annotated[str, Depends(current_user)]
RunStarter = Annotated[str, Depends(run_starter)]
OwnedRun = Annotated[dict[str, Any], Depends(owned_run)]
OwnedIdea = Annotated[dict[str, Any], Depends(owned_idea)]
