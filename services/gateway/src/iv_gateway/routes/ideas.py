"""History, versions, comparison, and the two runs that start from an existing idea: challenge and what-if."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query

from ivcommon.schemas import DIMENSIONS, Verdict, WhatIfChange

from .. import upstream
from ..deps import OwnedIdea, RunStarter, User, idea_of
from ..schemas import (
    ID_PATTERN,
    ChallengeBody,
    CompareCell,
    CompareDimension,
    CompareOut,
    CompareSide,
    IdeaItem,
    IdeaVersionItem,
    RunStarted,
    WhatIfBody,
)
from .runs import idea_payload, start_run

router = APIRouter(tags=["ideas"])


async def latest_verdict(idea_id: str) -> Verdict | None:
    """The newest stored verdict of an idea. Profile returns them oldest first."""
    stored = await upstream.profile("GET", "/verdicts", params={"idea_id": idea_id})
    return Verdict.model_validate(stored[-1]) if stored else None


# --------------------------------------------------------------------------- history


@router.get("/ideas", response_model=list[IdeaItem])
async def list_ideas(user_id: User) -> Any:
    """The signed-in user's ideas, newest first, each with its latest verdict."""
    return await upstream.profile("GET", "/ideas", params={"user_id": user_id})


@router.get("/ideas/{idea_id}/versions", response_model=list[IdeaVersionItem])
async def idea_versions(idea: OwnedIdea) -> Any:
    """Every version of the idea, oldest first, each with the idea's title and its verdict when it has one."""
    versions = await upstream.profile("GET", f"/ideas/{idea['id']}/versions")
    return [{**version, "title": idea.get("title", "")} for version in versions or []]


# --------------------------------------------------------------------------- comparison


def _side(idea: dict[str, Any], verdict: Verdict | None) -> CompareSide:
    if verdict is None:
        return CompareSide(idea_id=idea["id"], title=idea.get("title", ""))
    return CompareSide(
        idea_id=idea["id"], title=idea.get("title", ""), version=verdict.version, verdict=verdict.verdict,
        stability=verdict.stability, score=verdict.score, confidence=verdict.confidence,
    )


def _cells(verdict: Verdict | None) -> dict[str, CompareCell]:
    if verdict is None:
        return {}
    return {s.dimension: CompareCell(score=s.score, confidence=s.confidence) for s in verdict.scores if not s.abstained}


@router.get("/compare", response_model=CompareOut)
async def compare(
    user_id: User,
    a: Annotated[str, Query(pattern=ID_PATTERN)],
    b: Annotated[str, Query(pattern=ID_PATTERN)],
) -> CompareOut:
    """The latest verdict of two of the user's ideas, side by side on all six dimensions."""
    idea_a, idea_b = await idea_of(a, user_id), await idea_of(b, user_id)
    verdict_a, verdict_b = await latest_verdict(a), await latest_verdict(b)
    cells_a, cells_b = _cells(verdict_a), _cells(verdict_b)
    rows = []
    for dimension in DIMENSIONS:
        left, right = cells_a.get(dimension, CompareCell()), cells_b.get(dimension, CompareCell())
        both = left.score is not None and right.score is not None
        delta = round(right.score - left.score, 4) if both else None  # type: ignore[operator]
        rows.append(CompareDimension(dimension=dimension, a=left, b=right, delta=delta))
    return CompareOut(a=_side(idea_a, verdict_a), b=_side(idea_b, verdict_b), dimensions=rows)


# --------------------------------------------------------------------------- challenge and what-if


@router.post("/ideas/{idea_id}/challenge", response_model=RunStarted)
async def challenge(user_id: RunStarter, idea: OwnedIdea, body: ChallengeBody) -> RunStarted:
    """Ask the Skeptic and the Critic to attack one dimension of the idea's verdict."""
    payload = {**idea_payload(idea), "dimension": body.dimension, "claim": body.claim or ""}
    run_id = await start_run("challenge", user_id, payload, idea["id"])
    return RunStarted(run_id=run_id, idea_id=idea["id"])


@router.post("/ideas/{idea_id}/whatif", response_model=RunStarted)
async def whatif(user_id: RunStarter, idea: OwnedIdea, body: WhatIfBody) -> RunStarted:
    """Apply one change to the idea's latest verdict. The run stores the outcome as the next version."""
    verdict = await latest_verdict(idea["id"])
    if verdict is None:
        raise HTTPException(status_code=409, detail="the idea has no verdict yet")
    payload = {**idea_payload(idea), "version": verdict.version}
    change = body.change()
    if body.option_index is not None:
        options = verdict.what_would_make_go
        if body.option_index >= len(options):
            raise HTTPException(status_code=422, detail=f"the verdict offers {len(options)} option(s)")
        option = options[body.option_index]
        payload["option_index"] = body.option_index
        payload["option"] = option.model_dump(mode="json")
        if option.dimension in DIMENSIONS and option.to_score is not None:
            change = WhatIfChange(dimension=option.dimension, new_score=option.to_score, note=option.change)  # type: ignore[arg-type]
    if change is not None:
        payload["change"] = change.model_dump(mode="json", exclude_none=True)
    run_id = await start_run("whatif", user_id, payload, idea["id"])
    return RunStarted(run_id=run_id, idea_id=idea["id"])
