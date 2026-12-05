"""Apply one rubric to one idea and validate what the model says.

Order of events for `POST /score`:
  1. No evidence supplied: abstain at once, no model call.
  2. Ask the configured backend. `local` is the fine-tuned model behind llama.cpp, `hosted` is the
     tool layer (`llm_json`).
  3. The reply must be valid JSON with score 0 to 5, confidence 0 to 1, and a non-empty list of
     evidence ids that were all supplied in the request. An invalid reply is retried once.
  4. If the local model still fails, fall back to the hosted model. The fallback is counted and traced.
  5. If the hosted model fails too, abstain.

One failure is not an abstention: when the tool layer refuses the call because the run's budget is
used up (HTTP 409), `BudgetRefused` is raised and the route answers 409 as well. The orchestrator
then stops the run and asks the user, instead of deciding a verdict on scores that were never asked for.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from typing import Any

from prometheus_client import Counter
from pydantic import Field, field_validator

from ivcommon.clients import LLMOutputError, ReplayMiss, ServiceError, llm_json, post
from ivcommon.schemas import DimensionScore, Model, RubricScoreRequest
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import ScorerConfig
from .prompting import PROMPT_VERSION, build_messages, prompt_evidence
from .rubrics import load_rubric, rubric_id

AGENT = "scorer"
MAX_REASON_CHARS = 500

FALLBACKS = Counter(
    "iv_scorer_fallback_total", "Scores where the local model failed and the hosted model was asked", ["dimension"]
)
ABSTAINED = Counter("iv_scorer_abstained_total", "Scores the scorer declined to give", ["dimension", "why"])
SCORED = Counter("iv_scorer_scores_total", "Scores returned, by the backend that produced them", ["dimension", "backend"])


class BudgetRefused(RuntimeError):
    """The tool layer refused the model call: the run has reached a budget cap."""

    def __init__(self, exceeded: list[str]) -> None:
        super().__init__("budget_exceeded: " + (", ".join(exceeded) or "limit reached"))
        self.exceeded = exceeded


def budget_refusal(error: ServiceError) -> BudgetRefused | None:
    """The refusal behind a 409 `{"detail": "budget_exceeded", "exceeded": [...]}`, or None for any other failure."""
    if error.status != 409 or "budget_exceeded" not in error.detail:
        return None
    try:
        named = json.loads(error.detail).get("exceeded")
    except (ValueError, AttributeError):
        named = None
    return BudgetRefused([str(name) for name in named] if isinstance(named, list) else [])


class ScoreOutput(Model):
    """What the model must reply with (the rubric's output_schema)."""

    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1)
    reason: str


def bound_schema(allowed: Iterable[str]) -> type[ScoreOutput]:
    """ScoreOutput that also rejects an evidence id which was not supplied in this request."""
    known = frozenset(allowed)

    class BoundScoreOutput(ScoreOutput):
        @field_validator("evidence_ids")
        @classmethod
        def _only_supplied(cls, value: list[str]) -> list[str]:
            unknown = [evidence_id for evidence_id in value if evidence_id not in known]
            if unknown:
                raise ValueError(f"evidence ids not in the supplied evidence: {unknown[:5]}")
            return list(dict.fromkeys(value))

    BoundScoreOutput.__name__ = "ScoreOutput"
    return BoundScoreOutput


def parse_output(text: Any, schema: type[ScoreOutput]) -> ScoreOutput:
    """Validate one raw reply. Raises ValueError (pydantic's ValidationError is one) when it is not usable."""
    data = text
    if isinstance(text, str):
        body = text.strip()
        if body.startswith("```"):
            body = body.strip("`")
            body = body[body.find("{") :] if "{" in body else body
        data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return schema.model_validate(data)


def grammar_schema(allowed: list[str]) -> dict[str, Any]:
    """JSON schema for llama.cpp's grammar. Ranges on numbers are not enforced there, so the
    service still validates the reply itself."""
    return {
        "type": "object",
        "properties": {
            "score": {"type": "number"},
            "confidence": {"type": "number"},
            "evidence_ids": {"type": "array", "items": {"type": "string", "enum": allowed}, "minItems": 1},
            "reason": {"type": "string"},
        },
        "required": ["score", "confidence", "evidence_ids", "reason"],
        "additionalProperties": False,
    }


def _short(error: Exception) -> str:
    return " ".join(str(error).split())[:300]


def _abstain(request: RubricScoreRequest, rubric_version: str, why: str, reason: str) -> DimensionScore:
    ABSTAINED.labels(request.dimension, why).inc()
    return DimensionScore(
        dimension=request.dimension, score=None, confidence=0.0, evidence_ids=[], features=request.features,
        reason=f"abstained: {reason}", rubric_version=rubric_version, model="", abstained=True,
    )


async def _ask_local(
    request: RubricScoreRequest,
    messages: list[dict[str, str]],
    schema: type[ScoreOutput],
    allowed: list[str],
    config: ScorerConfig,
    tracer: Tracer,
    parent_step: int,
) -> ScoreOutput | None:
    """The fine-tuned model on the llama.cpp server. One retry on an invalid reply, none when the
    server itself fails. Returns None when no valid reply was obtained, or when no slot on the
    server became free within `local_queue_s` (the caller then asks the hosted model)."""
    slots = _local_slots(config.local_slots)
    try:
        await asyncio.wait_for(slots.acquire(), timeout=config.local_queue_s)
    except TimeoutError:
        async with tracer.step(
            request.run_id, AGENT, "llm_call", tool="model-server",
            input={"dimension": request.dimension, "prompt": PROMPT_VERSION, "attempt": 0},
            parent_step=parent_step,
        ) as span:
            span.set(model=config.model, error=f"model server busy: no free slot within {config.local_queue_s:g} s")
        return None
    try:
        return await _ask_local_in_slot(request, messages, schema, allowed, config, tracer, parent_step)
    finally:
        slots.release()


_slots: tuple[asyncio.AbstractEventLoop, int, asyncio.Semaphore] | None = None


def _local_slots(size: int) -> asyncio.Semaphore:
    """One semaphore per event loop (the service has one; tests start a new loop per test)."""
    global _slots
    loop = asyncio.get_running_loop()
    if _slots is None or _slots[0] is not loop or _slots[1] != size:
        _slots = (loop, size, asyncio.Semaphore(max(size, 1)))
    return _slots[2]


async def _ask_local_in_slot(
    request: RubricScoreRequest,
    messages: list[dict[str, str]],
    schema: type[ScoreOutput],
    allowed: list[str],
    config: ScorerConfig,
    tracer: Tracer,
    parent_step: int,
) -> ScoreOutput | None:
    error = ""
    for attempt in range(2):
        asked = messages
        if error:
            asked = [*messages, {"role": "user", "content": f"Your last reply was rejected: {error}. Reply with valid JSON only."}]
        body = {
            "model": config.model,
            "messages": asked,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "dimension_score", "strict": True, "schema": grammar_schema(allowed)},
            },
        }
        async with tracer.step(
            request.run_id, AGENT, "llm_call", tool="model-server",
            input={"dimension": request.dimension, "prompt": PROMPT_VERSION, "attempt": attempt + 1},
            parent_step=parent_step,
        ) as span:
            span.set(model=config.model, retries=attempt)
            try:
                raw = await post(
                    f"{settings.model_server_url}/v1/chat/completions", body, timeout=config.local_timeout_s, retries=0
                )
            except ServiceError as exc:
                span.set(error=f"model server: {_short(exc)}")
                return None
            try:
                content = raw["choices"][0]["message"]["content"]
                usage = raw.get("usage") or {}
                span.set(
                    output=content,
                    tokens_in=int(usage.get("prompt_tokens") or 0),
                    tokens_out=int(usage.get("completion_tokens") or 0),
                )
                return parse_output(content, schema)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                error = _short(exc)
                span.set(error=f"invalid output: {error}")
    return None


async def _ask_hosted(
    request: RubricScoreRequest,
    messages: list[dict[str, str]],
    schema: type[ScoreOutput],
    config: ScorerConfig,
    parent_step: int,
) -> tuple[ScoreOutput, str] | None:
    """The hosted model through the tool layer. `llm_json` validates against `schema` and retries
    once itself; the tool layer traces the call. Returns None when it gives up, and raises
    `BudgetRefused` when the tool layer refused the call for the run's budget."""
    try:
        output, response = await llm_json(
            agent=AGENT, system=messages[0]["content"], user=messages[1]["content"], schema=schema,
            run_id=request.run_id, tier=config.fallback_tier, parent_step=parent_step,
            max_tokens=config.hosted_max_tokens, temperature=config.temperature,
        )
    except ServiceError as exc:
        refused = budget_refusal(exc)
        if refused is not None:
            raise refused from exc
        return None
    except (LLMOutputError, ReplayMiss, ValueError):
        return None
    return output, response.model or f"hosted:{config.fallback_tier}"


async def score(request: RubricScoreRequest, config: ScorerConfig, tracer: Tracer) -> DimensionScore:
    """The model's judgment for one dimension, or an abstention. Never raises for a bad model reply;
    raises `BudgetRefused` when the run's budget is used up."""
    rubric = load_rubric(request.dimension)
    version = rubric_id(rubric)
    allowed = [evidence_id for evidence_id, _ in prompt_evidence(request.evidence)]
    async with tracer.step(
        request.run_id, AGENT, "decision", tool="score",
        input={"dimension": request.dimension, "rubric": version, "backend": config.backend, "evidence": len(allowed)},
        parent_step=request.parent_step,
    ) as span:
        if not allowed:
            span.set(output={"abstained": True, "why": "no_evidence"})
            return _abstain(request, version, "no_evidence", "no evidence was supplied, so there is nothing to cite")

        messages = build_messages(
            request.dimension, rubric, request.idea_text, request.evidence, request.features, request.profile
        )
        schema = bound_schema(allowed)
        output: ScoreOutput | None = None
        model, backend, fallback = "", config.backend, False
        if config.backend == "local":
            output = await _ask_local(request, messages, schema, allowed, config, tracer, span.step_id)
            model = config.model
            if output is None:
                fallback, backend = True, "hosted"
                FALLBACKS.labels(request.dimension).inc()
        if output is None:
            hosted = await _ask_hosted(request, messages, schema, config, span.step_id)
            if hosted is not None:
                output, model = hosted

        if output is None:
            span.set(output={"abstained": True, "why": "invalid_output", "fallback": fallback})
            return _abstain(request, version, "invalid_output", "the model gave no valid, evidence-backed answer")

        SCORED.labels(request.dimension, backend).inc()
        span.set(
            model=model,
            output={"score": output.score, "confidence": output.confidence, "evidence_ids": output.evidence_ids,
                    "fallback": fallback, "abstained": False},
        )
        return DimensionScore(
            dimension=request.dimension, score=output.score, confidence=output.confidence,
            evidence_ids=output.evidence_ids, features=request.features,
            reason=clip_reason(output.reason), rubric_version=version, model=model,
        )


def clip_reason(text: str, limit: int = MAX_REASON_CHARS) -> str:
    """The reason on one line, at most `limit` characters, cut after a whole sentence or word."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    head = flat[:limit]
    sentence_end = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    if sentence_end >= limit // 2:
        return head[: sentence_end + 1]
    word_end = head.rfind(" ")
    return (head[:word_end] if word_end > 0 else head[: limit - 1]).rstrip(",;:") + "…"
