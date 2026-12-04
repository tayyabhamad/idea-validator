"""Critic and Guardrails service (M12): POST /check, POST /guard/input, POST /guard/budget."""

from __future__ import annotations

from ivcommon.schemas import (
    BudgetGuardRequest,
    BudgetGuardResponse,
    CheckRequest,
    CheckResponse,
    InputGuardRequest,
    InputGuardResponse,
)
from ivcommon.service import create_app
from ivcommon.trace import Tracer

from .check import check_claims
from .config import CriticConfig, load_config
from .guards import guard_budget, guard_input
from .prompts import load_prompt

tracer = Tracer("critic")
_config: CriticConfig | None = None


def config() -> CriticConfig:
    """Read once from the ConfigMap file. A changed ConfigMap needs a rollout."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


async def _ready() -> bool:
    config()
    load_prompt("judge")
    return True


app = create_app("critic", ready=_ready)


@app.post("/check", response_model=CheckResponse)
async def post_check(request: CheckRequest) -> CheckResponse:
    return await check_claims(request, config(), tracer)


@app.post("/guard/input", response_model=InputGuardResponse)
async def post_guard_input(request: InputGuardRequest) -> InputGuardResponse:
    step_input = {"kind": request.kind, "chars": len(request.text)}  # never the text itself
    async with tracer.step(request.run_id, "critic", "decision", tool="guard.input", input=step_input) as span:
        response = guard_input(request, config())
        span.set(output={"allowed": response.allowed, "flags": response.flags})
    return response


@app.post("/guard/budget", response_model=BudgetGuardResponse)
async def post_guard_budget(request: BudgetGuardRequest) -> BudgetGuardResponse:
    step_input = {"action": request.action, "estimate_cost_usd": request.estimate_cost_usd, "estimate_pages": request.estimate_pages}
    async with tracer.step(request.run_id, "critic", "decision", tool="guard.budget", input=step_input) as span:
        response = guard_budget(request)
        span.set(output={"decision": response.decision})
    return response
