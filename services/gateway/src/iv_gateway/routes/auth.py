"""Register, log in, and the signed-in user's own profile."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import ValidationError

from ivcommon.clients import ServiceError
from ivcommon.schemas import StudentProfile

from .. import upstream
from ..auth import issue_token
from ..config import config
from ..deps import User, ip_guard
from ..schemas import LoginBody, RegisterBody, TokenOut

router = APIRouter(tags=["auth"])


def _token(user_id: str) -> TokenOut:
    return TokenOut(token=issue_token(user_id, config().token_ttl_minutes), user_id=user_id)


@router.post("/auth/register", response_model=TokenOut, dependencies=[Depends(ip_guard)])
async def register(body: RegisterBody) -> TokenOut:
    """Create the user in profile (a taken email is 409), then sign them in."""
    created = await upstream.profile("POST", "/users", body={"email": body.email, "password": body.password})
    return _token(str(created["user_id"]))


@router.post("/auth/login", response_model=TokenOut, dependencies=[Depends(ip_guard)])
async def login(body: LoginBody) -> TokenOut:
    try:
        verified = await upstream.profile("POST", "/users/verify", body={"email": body.email, "password": body.password})
    except ServiceError as exc:
        if exc.status == 401:
            raise HTTPException(status_code=401, detail="wrong email or password") from exc
        raise
    return _token(str(verified["user_id"]))


@router.get("/profile", response_model=StudentProfile)
async def get_profile(user_id: User) -> StudentProfile:
    return StudentProfile.model_validate(await upstream.profile("GET", f"/profiles/{user_id}"))


@router.put("/profile", response_model=StudentProfile)
async def put_profile(user_id: User, body: Annotated[dict[str, Any], Body()]) -> StudentProfile:
    """Check the edit against `StudentProfile` here, at the edge. The user id is the token's, never the body's."""
    try:
        wanted = StudentProfile.model_validate({**body, "user_id": user_id})
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_input=False, include_context=False)) from exc
    sent = wanted.model_fields_set - {"user_id", "version"}  # fields left out keep their stored value
    stored = await upstream.profile("PUT", f"/profiles/{user_id}", body=wanted.model_dump(mode="json", include=sent))
    return StudentProfile.model_validate(stored)
