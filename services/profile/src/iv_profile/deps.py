"""Wiring: how a route gets the service it calls."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from . import kv
from .db import get_session
from .repositories.cache import CacheRepository
from .services.cache import CacheService
from .services.ideas import ConversationService, IdeaService, VerdictService
from .services.runs import ApprovalService, RunService
from .services.users import ProfileService, UserService

DbSession = Annotated[Session, Depends(get_session)]


def user_service(session: DbSession) -> UserService:
    return UserService(session)


def profile_service(session: DbSession) -> ProfileService:
    return ProfileService(session)


def idea_service(session: DbSession) -> IdeaService:
    return IdeaService(session)


def verdict_service(session: DbSession) -> VerdictService:
    return VerdictService(session)


def conversation_service(session: DbSession) -> ConversationService:
    return ConversationService(session)


def run_service(session: DbSession) -> RunService:
    return RunService(session)


def approval_service(session: DbSession) -> ApprovalService:
    return ApprovalService(session)


def cache_service(session: DbSession) -> CacheService:
    return CacheService(CacheRepository(kv.client()), ProfileService(session))
