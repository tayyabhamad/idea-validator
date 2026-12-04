"""Scoring Model service (M10): POST /score applies one rubric to one idea."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from ivcommon.clients import get
from ivcommon.schemas import DimensionScore, RubricScoreRequest
from ivcommon.service import create_app
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import ScorerConfig, load_config
from .engine import BudgetRefused, score
from .prompting import load_template
from .rubrics import load_all

tracer = Tracer("scorer")
_config: ScorerConfig | None = None


def config() -> ScorerConfig:
    """Read once. Changing the backend (SCORER_BACKEND or models.yaml) needs a rollout."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


async def _ready() -> bool:
    """Ready when the rubrics and the prompt load and, for the local backend, the model server
    answers its `/health` with 200 (llama.cpp returns 503 while the model is loading)."""
    load_all()
    load_template()
    if config().backend == "local":
        await get(f"{settings.model_server_url}/health", timeout=3.0, retries=0)
    return True


app = create_app("scorer", ready=_ready)


@app.exception_handler(BudgetRefused)
async def _budget_refused(_: Request, exc: BudgetRefused) -> JSONResponse:
    """Passed on in the tool layer's own words, so the orchestrator can stop the run and ask the user."""
    return JSONResponse({"detail": "budget_exceeded", "exceeded": exc.exceeded}, status_code=409)


@app.post("/score", response_model=DimensionScore)
async def post_score(request: RubricScoreRequest) -> DimensionScore:
    return await score(request, config(), tracer)
