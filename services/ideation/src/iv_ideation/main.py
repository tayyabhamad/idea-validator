"""Idea Generator agents service (M8): POST /ideate, POST /gaps, POST /skeptic.

One endpoint per agent. The orchestrator (M3) runs the bounded debate between them.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from ivcommon.clients import LLMOutputError, ReplayMiss, ServiceError
from ivcommon.schemas import IdeasPayload, IdeateRequest, ObjectionsResponse, SkepticRequest
from ivcommon.service import create_app
from ivcommon.trace import Tracer

from .gap_analyst import analyse_gaps
from .ideator import IDEATOR_VERSION, ideate
from .prompts import load_prompt
from .skeptic import object_to

PROMPTS = (("ideator", IDEATOR_VERSION), ("gap_analyst", "v1"), ("skeptic", "v1"), ("skeptic_challenge", "v1"))
tracer = Tracer("ideation")


async def _ready() -> bool:
    for name, version in PROMPTS:  # a missing prompt file means the pod cannot serve
        load_prompt(name, version)
    return True


app = create_app("ideation", ready=_ready)


@app.exception_handler(ServiceError)
async def _upstream_failed(_: Request, exc: ServiceError) -> JSONResponse:
    """A refused model call (run budget used up) is passed on as 409 so the orchestrator can ask the user."""
    if exc.status == 409:
        return JSONResponse({"detail": "budget_exceeded"}, status_code=409)
    return JSONResponse({"detail": f"upstream call failed: {exc}"[:400]}, status_code=502)


@app.exception_handler(LLMOutputError)
@app.exception_handler(ReplayMiss)
async def _model_failed(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": f"model output unusable: {exc}"[:400]}, status_code=502)


@app.post("/ideate", response_model=IdeasPayload)
async def post_ideate(request: IdeateRequest) -> IdeasPayload:
    return await ideate(request, tracer)


@app.post("/gaps", response_model=IdeasPayload)
async def post_gaps(payload: IdeasPayload) -> IdeasPayload:
    return await analyse_gaps(payload, tracer)


@app.post("/skeptic", response_model=ObjectionsResponse)
async def post_skeptic(request: SkepticRequest) -> ObjectionsResponse:
    return await object_to(request, tracer)
