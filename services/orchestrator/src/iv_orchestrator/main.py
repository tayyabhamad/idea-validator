"""Orchestrator service (M3): start a run, read it, answer its questions, approve or decline a costly step."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from ivcommon.clients import ServiceError
from ivcommon.schemas import RunStart, RunStatus
from ivcommon.service import create_app

from .config import load_prompt
from .models import AnswerBody, ApproveBody
from .runtime import RunConflict, RunNotFound, Runtime

_runtime: Runtime | None = None


def runtime() -> Runtime:
    """One runtime per process. It reads `budgets.yaml` once; a changed ConfigMap needs a rollout."""
    global _runtime
    if _runtime is None:
        _runtime = Runtime()
    return _runtime


async def _ready() -> bool:
    runtime()
    load_prompt("questions")
    load_prompt("whatif_rewrite")
    return True


app = create_app("orchestrator", ready=_ready)


@app.exception_handler(RunNotFound)
async def _not_found(_: Request, exc: RunNotFound) -> JSONResponse:
    return JSONResponse({"detail": f"run {exc} not found"}, status_code=404)


@app.exception_handler(RunConflict)
async def _conflict(_: Request, exc: RunConflict) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(ValueError)
async def _invalid(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.exception_handler(ServiceError)
async def _upstream(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": f"upstream call failed: {exc}"[:400]}, status_code=502)


@app.post("/runs", response_model=RunStatus, status_code=202)
async def post_run(start: RunStart) -> RunStatus:
    """Accept the run and return at once. It executes in the background; follow it with GET or the event stream."""
    return await runtime().start(start)


@app.get("/runs/{run_id}", response_model=RunStatus)
async def get_run(run_id: str) -> RunStatus:
    return await runtime().status(run_id)


@app.post("/runs/{run_id}/answer", response_model=RunStatus)
async def post_answer(run_id: str, body: AnswerBody) -> RunStatus:
    return await runtime().answer(run_id, body.answers)


@app.post("/runs/{run_id}/approve", response_model=RunStatus)
async def post_approve(run_id: str, body: ApproveBody) -> RunStatus:
    return await runtime().approve(run_id, body.approve)
