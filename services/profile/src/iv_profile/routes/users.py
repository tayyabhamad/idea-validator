"""Routes for users and profiles."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends

from ivcommon.schemas import StudentProfile

from ..deps import profile_service, user_service
from ..schemas import Credentials, UserOut, VerifyIn
from ..services.users import ProfileService, UserService

router = APIRouter(tags=["users"])


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: Credentials, service: Annotated[UserService, Depends(user_service)]) -> UserOut:
    user = service.register(body.email, body.password)
    return UserOut(user_id=user.id, email=user.email)


@router.post("/users/verify", response_model=UserOut)
def verify_user(body: VerifyIn, service: Annotated[UserService, Depends(user_service)]) -> UserOut:
    user = service.verify(body.email, body.password)
    return UserOut(user_id=user.id, email=user.email)


@router.get("/profiles/{user_id}", response_model=StudentProfile)
def get_profile(user_id: str, service: Annotated[ProfileService, Depends(profile_service)]) -> StudentProfile:
    return service.get(user_id)


@router.put("/profiles/{user_id}", response_model=StudentProfile)
def put_profile(
    user_id: str,
    body: Annotated[dict[str, Any], Body()],
    service: Annotated[ProfileService, Depends(profile_service)],
) -> StudentProfile:
    # The body is checked against `StudentProfile` in the service, where the user id and version are known.
    return service.update(user_id, body)
