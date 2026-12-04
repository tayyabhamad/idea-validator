"""Validation agents service (M9): POST /score/{scorer} runs one of the four scorers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from ivcommon.schemas import DIMENSIONS, ScoreRequest, ScorerName, ScorerResult
from ivcommon.service import create_app

from . import competition_differentiation, demand_pain, feasibility_learning, risk
from .base import Run, tracer
from .config import load_prompt, validator_settings
from .rubrics import load_rubric

SCORERS: dict[str, Callable[[Run], Awaitable[ScorerResult]]] = {
    demand_pain.SCORER: demand_pain.run,
    competition_differentiation.SCORER: competition_differentiation.run,
    feasibility_learning.SCORER: feasibility_learning.run,
    risk.SCORER: risk.run,
}


async def _ready() -> bool:
    """Ready when every file the scorers read is present and valid."""
    validator_settings()
    feasibility_learning.effort_table()
    risk.risk_rules()
    load_prompt(feasibility_learning.PROMPT)
    for dimension in DIMENSIONS:
        load_rubric(dimension)
    return True


app = create_app("validators", ready=_ready)


@app.post("/score/{scorer}", response_model=ScorerResult)
async def post_score(scorer: ScorerName, request: ScoreRequest) -> ScorerResult:
    ctx = Run(request=request, scorer=scorer, settings=validator_settings())
    async with tracer.step(
        request.run_id, ctx.agent, "decision", tool=scorer,
        input={"idea_id": request.idea.idea_id, "title": request.idea.title[:200]}, parent_step=request.parent_step,
    ) as span:
        ctx.step = span.step_id
        result = await SCORERS[scorer](ctx)
        span.set(output={
            "scores": {s.dimension: (None if s.abstained else s.score) for s in result.scores},
            "confidence": {s.dimension: s.confidence for s in result.scores},
            "facts": result.facts.model_dump(mode="json"),
            "evidence": len(result.evidence),
        })
    return result
