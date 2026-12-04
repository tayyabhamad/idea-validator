"""Skeptic: argues against each idea with evidence from the knowledge base.

An objection is kept only if it cites evidence that this request retrieved. In challenge mode
(one validated idea, its scores and a focus dimension) it objects to that dimension's score.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from prometheus_client import Counter

from ivcommon.clients import llm_json
from ivcommon.schemas import Dimension, Model, Objection, ObjectionsResponse, SkepticRequest
from ivcommon.trace import Tracer

from . import kb
from .config import LIMITS
from .prompts import data_block, load_prompt
from .text import one_line

OBJECTIONS = Counter("iv_ideation_objections_total", "Objections raised by the Skeptic", ["outcome"])


class ObjectionDraft(Model):
    dimension: Dimension
    claim: str
    evidence_ids: list[str]


class SkepticOutput(Model):
    objections: list[ObjectionDraft]


@dataclass(frozen=True)
class Target:
    ref: str
    query: str
    prompt: str  # prompt file name
    data: dict[str, Any]
    focus: Dimension | None = None


def _targets(request: SkepticRequest) -> list[Target]:
    targets = [
        Target(
            ref=idea.ref,
            query=f"{idea.title}. {idea.pitch}",
            prompt="skeptic",
            data={"idea": {
                "title": idea.title, "pitch": idea.pitch, "target_user": idea.target_user,
                "core_features": idea.core_features, "est_hours": idea.est_hours, "complaints_it_answers": idea.complaints,
            }},
        )
        for idea in request.ideas
    ]
    if request.idea is not None:
        focus = request.focus_dimension
        scores = [score for score in request.scores if focus is None or score.dimension == focus]
        targets.append(
            Target(
                ref=request.idea.idea_id,
                query=f"{request.idea.title}. {request.idea.text}",
                prompt="skeptic_challenge",
                data={
                    "idea": {"title": request.idea.title, "text": request.idea.text},
                    "scores_under_challenge": [
                        {"dimension": score.dimension, "score": score.score, "confidence": score.confidence,
                         "reason": score.reason, "abstained": score.abstained}
                        for score in scores
                    ],
                },
                focus=focus,
            )
        )
    return targets


async def object_to(request: SkepticRequest, tracer: Tracer) -> ObjectionsResponse:
    run_id = request.run_id
    targets = _targets(request)
    limit = asyncio.Semaphore(LIMITS.concurrency)
    step_input = {"targets": [target.ref for target in targets], "focus": request.focus_dimension}

    async with tracer.step(run_id, "skeptic", "decision", tool="skeptic", input=step_input, parent_step=request.parent_step) as root:
        discarded: dict[str, int] = {}

        async def one(target: Target) -> list[Objection]:
            prompt = load_prompt(target.prompt)
            async with limit:
                hits = await kb.search(
                    tracer, run_id, "skeptic", target.query, kinds=None, top_k=LIMITS.search_top_k, parent_step=root.step_id
                )
                if not hits:  # no evidence, no objection: the Skeptic may not argue from its own memory
                    return []
                reply, _ = await llm_json(
                    agent="skeptic",
                    system=prompt.system,
                    user=prompt.render(
                        max=LIMITS.max_objections,
                        focus=target.focus or "any",
                        data=data_block({**target.data, "evidence": kb.evidence_rows(hits)}),
                    ),
                    schema=SkepticOutput,
                    run_id=run_id,
                    parent_step=root.step_id,
                    max_tokens=700,
                )
            retrieved = {hit.evidence_id for hit in hits}
            kept: list[Objection] = []
            for draft in reply.objections:
                evidence_ids = [evidence_id for evidence_id in dict.fromkeys(draft.evidence_ids) if evidence_id in retrieved]
                claim = one_line(draft.claim, 500)
                if not evidence_ids or not claim:
                    outcome = "no_evidence"
                elif target.focus is not None and draft.dimension != target.focus:
                    outcome = "off_focus"
                elif len(kept) >= LIMITS.max_objections:
                    outcome = "over_limit"
                else:
                    outcome = "kept"
                    kept.append(Objection(ref=target.ref, dimension=draft.dimension, claim=claim, evidence_ids=evidence_ids))
                OBJECTIONS.labels(outcome).inc()
                if outcome != "kept":
                    discarded[target.ref] = discarded.get(target.ref, 0) + 1
            return kept

        per_target = await asyncio.gather(*(one(target) for target in targets))
        objections = [objection for group in per_target for objection in group]
        root.set(output={"objections": len(objections), "discarded": discarded})
    return ObjectionsResponse(objections=objections)
