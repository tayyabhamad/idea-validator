"""Routes for ideas, idea versions, verdicts and conversations."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ivcommon.schemas import Verdict

from ..deps import conversation_service, idea_service, verdict_service
from ..schemas import ConversationOut, IdeaCreate, IdeaOut, Turn, VerdictStored, VersionCreate, VersionOut
from ..services.ideas import ConversationService, IdeaService, VerdictService

router = APIRouter(tags=["ideas"])

Ideas = Annotated[IdeaService, Depends(idea_service)]
Verdicts = Annotated[VerdictService, Depends(verdict_service)]
Conversations = Annotated[ConversationService, Depends(conversation_service)]


@router.post("/ideas", response_model=IdeaOut, status_code=201)
def create_idea(body: IdeaCreate, service: Ideas) -> IdeaOut:
    return service.create(body)


@router.get("/ideas", response_model=list[IdeaOut])
def list_ideas(user_id: Annotated[str, Query(min_length=1)], service: Ideas) -> list[IdeaOut]:
    return service.list_for_user(user_id)


@router.get("/ideas/{idea_id}", response_model=IdeaOut)
def get_idea(idea_id: str, service: Ideas) -> IdeaOut:
    return service.get(idea_id)


@router.post("/ideas/{idea_id}/versions", response_model=VersionOut, status_code=201)
def create_version(idea_id: str, body: VersionCreate, service: Ideas) -> VersionOut:
    return service.add_version(idea_id, body.text, body.change_note)


@router.get("/ideas/{idea_id}/versions", response_model=list[VersionOut])
def list_versions(idea_id: str, service: Ideas) -> list[VersionOut]:
    return service.versions(idea_id)


@router.post("/verdicts", response_model=VerdictStored, status_code=201)
def store_verdict(body: Verdict, service: Verdicts) -> VerdictStored:
    return service.store(body)


@router.get("/verdicts", response_model=list[Verdict])
def list_verdicts(
    idea_id: Annotated[str, Query(min_length=1)],
    service: Verdicts,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> list[Verdict]:
    return service.list_for_idea(idea_id, version)


@router.post("/conversations/{idea_id}/turns", response_model=ConversationOut, status_code=201)
def add_turn(idea_id: str, body: Turn, service: Conversations) -> ConversationOut:
    return service.add_turn(idea_id, body)


@router.get("/conversations/{idea_id}", response_model=ConversationOut)
def get_conversation(idea_id: str, service: Conversations) -> ConversationOut:
    return service.get(idea_id)
