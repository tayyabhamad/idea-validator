"""Starting runs, following them live, answering them, and reading their trace."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterable
from typing import Annotated, Any

from fastapi import APIRouter, Body, Header, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import ValidationError

from ivcommon.clients import ServiceError
from ivcommon.schemas import RunStart, RunStatus, TraceRecord

from .. import store, upstream
from ..config import config
from ..deps import OwnedRun, RunStarter, User, idea_of
from ..events import closing_event, stream_events
from ..metrics import APPROVALS, RUNS_STARTED
from ..schemas import AnswerBody, ApproveBody, DiscoverBody, RunStarted, ValidateBody

log = logging.getLogger("iv_gateway.runs")
router = APIRouter(tags=["runs"])


def idea_payload(idea: dict[str, Any]) -> dict[str, Any]:
    """What a run needs to know about the idea it works on."""
    return {
        "idea_id": idea["id"],
        "version": idea.get("latest_version") or 1,
        "title": idea.get("title", ""),
        "text": idea.get("text", ""),
    }


async def start_run(kind: str, user_id: str, payload: dict[str, Any], idea_id: str | None = None) -> str:
    """Create the run record in profile, then hand the run to the orchestrator.

    A run the orchestrator did not take is marked failed, so no record stays `queued` for ever.
    """
    run_id = f"run_{uuid.uuid4().hex[:16]}"
    await upstream.profile(
        "POST", "/runs",
        body={"run_id": run_id, "kind": kind, "user_id": user_id, "idea_id": idea_id, "status": "queued"},
    )
    start = RunStart(run_id=run_id, kind=kind, user_id=user_id, payload=payload)  # type: ignore[arg-type]
    try:
        await upstream.orchestrator("POST", "/runs", body=start.model_dump(mode="json"))
    except ServiceError as exc:
        log.error("orchestrator did not take run %s: status %s", run_id, exc.status)
        try:
            await upstream.profile(
                "PATCH", f"/runs/{run_id}", body={"status": "failed", "error": "the run could not be started"}
            )
        except ServiceError:
            log.error("run %s could not be marked failed", run_id)
        raise HTTPException(status_code=502, detail="the run could not be started") from exc
    RUNS_STARTED.labels(kind).inc()
    return run_id


async def live_status(run: dict[str, Any]) -> RunStatus:
    """The orchestrator's view of the run while it has one, otherwise the record stored in profile."""
    stored = RunStatus.model_validate(run)
    try:
        raw = await upstream.orchestrator("GET", f"/runs/{stored.run_id}", timeout=config().status_timeout_s)
        live = RunStatus.model_validate(raw)
    except (ServiceError, ValidationError):
        return stored
    return live.model_copy(update={"user_id": stored.user_id})


def _status(raw: Any, run: dict[str, Any]) -> RunStatus:
    return RunStatus.model_validate(raw).model_copy(update={"user_id": run["user_id"]})


# --------------------------------------------------------------------------- start


@router.post("/validate", response_model=RunStarted, response_model_exclude_none=True)
async def validate(user_id: RunStarter, body: ValidateBody) -> RunStarted:
    """Validate a new idea (`title`, `text`) or the latest version of an existing one (`idea_id`)."""
    if body.idea_id is not None:
        idea = await idea_of(body.idea_id, user_id)
        if not idea.get("latest_version"):
            raise HTTPException(status_code=409, detail="the idea has no text to validate")
    else:
        idea = await upstream.profile(
            "POST", "/ideas", body={"user_id": user_id, "title": body.title, "text": body.text, "source": "own"}
        )
    run_id = await start_run("validate", user_id, idea_payload(idea), idea["id"])
    return RunStarted(run_id=run_id, idea_id=idea["id"])


@router.post("/discover", response_model=RunStarted, response_model_exclude_none=True)
async def discover(user_id: RunStarter, body: Annotated[DiscoverBody | None, Body()] = None) -> RunStarted:
    """Find ideas for the signed-in user's profile, steered by an optional wish."""
    wish = (body.wish if body else None) or ""
    return RunStarted(run_id=await start_run("discover", user_id, {"wish": wish}))


# --------------------------------------------------------------------------- follow


@router.get("/runs/{run_id}", response_model=RunStatus)
async def get_run(run: OwnedRun) -> RunStatus:
    return await live_status(run)


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def run_events(
    run: OwnedRun, last_event_id: Annotated[str | None, Header()] = None
) -> AsyncIterable[ServerSentEvent]:
    """Server-Sent Events of `RunEvent`. Send `Last-Event-ID` to continue after the last event received.

    The token is read from the `Authorization` header like everywhere else, so the page reads this
    stream with `fetch`, not `EventSource` (which cannot set headers).
    """
    rules = config()
    async for item in stream_events(
        store.client(), run["run_id"], last_event_id,
        keepalive_seconds=rules.keepalive_seconds, batch=rules.sse_batch, finished=closing_event(run),
    ):
        yield item


# --------------------------------------------------------------------------- answer


@router.post("/runs/{run_id}/answer", response_model=RunStatus)
async def answer(run: OwnedRun, body: AnswerBody) -> RunStatus:
    """Answers to the run's clarifying questions, by question id."""
    raw = await upstream.orchestrator("POST", f"/runs/{run['run_id']}/answer", body={"answers": body.answers})
    return _status(raw, run)


@router.post("/runs/{run_id}/approve", response_model=RunStatus)
async def approve(run: OwnedRun, body: ApproveBody) -> RunStatus:
    """Approve or decline the costly step the run is waiting on. The decision is recorded in profile."""
    run_id = run["run_id"]
    prompt = (await live_status(run)).approval  # read now: the orchestrator clears it once it has the decision
    raw = await upstream.orchestrator("POST", f"/runs/{run_id}/approve", body={"approve": body.approve})
    decision = "approved" if body.approve else "declined"
    APPROVALS.labels(decision).inc()
    try:
        await upstream.profile("POST", "/approvals", body={
            "run_id": run_id,
            "action": prompt.action if prompt else "unknown",
            "decision": decision,
            "estimate_cost_usd": prompt.estimate_cost_usd if prompt else 0.0,
        })
    except ServiceError as exc:
        # The run has already resumed, so the user's request did succeed. The gap is logged, not hidden.
        log.error("approval for run %s was forwarded but not recorded: status %s", run_id, exc.status)
    return _status(raw, run)


# --------------------------------------------------------------------------- trace and operations


@router.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
async def run_trace(run: OwnedRun) -> Any:
    return await upstream.agentops("GET", f"/runs/{run['run_id']}/trace")


@router.get("/ops/summary")
async def ops_summary(_: User) -> dict[str, Any]:
    """Dashboard numbers from AgenticOps: cost per verdict, latency per agent, cache hit rate, fallbacks, approvals."""
    summary = await upstream.agentops("GET", "/summary")
    return summary if isinstance(summary, dict) else {}
