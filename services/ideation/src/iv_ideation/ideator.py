"""Ideator: proposes ideas from the profile, niches and gaps. The rules are enforced in code afterwards.

An idea survives only if it cites gap evidence that was supplied, fits the student's hours,
and is not a renamed copy of a product already in the knowledge base.
"""

from __future__ import annotations

import asyncio

from prometheus_client import Counter

from ivcommon.clients import llm_json
from ivcommon.schemas import EvidenceItem, GeneratedIdea, IdeasPayload, IdeateRequest, Model
from ivcommon.trace import Tracer

from . import kb
from .config import LIMITS, Limits
from .prompts import data_block, load_prompt
from .text import containment, content_words, name_similarity, one_line, title_key

IDEAS = Counter("iv_ideation_ideas_total", "Ideas proposed by the Ideator, by what happened to them", ["outcome"])
# v2 spreads the ideas over different niches and target users and knows which niches were added for variety.
IDEATOR_VERSION = "v2"


class IdeaDraft(Model):
    """One idea as the model writes it. The ref is assigned in code."""

    title: str
    pitch: str
    target_user: str
    core_features: list[str]
    niche_id: str
    gap_evidence_ids: list[str]
    est_hours: float


class IdeatorOutput(Model):
    ideas: list[IdeaDraft]


def copy_of(idea: GeneratedIdea, hits: list[EvidenceItem], limits: Limits = LIMITS) -> EvidenceItem | None:
    """The existing product this idea copies, if one of the top hits has a near-identical name or summary."""
    pitch_words = content_words(idea.pitch)
    for hit in hits[: limits.copy_top_k]:
        if name_similarity(idea.title, hit.card_name) >= limits.copy_name_ratio:
            return hit
        long_enough = len(pitch_words) >= limits.copy_min_words
        if long_enough and containment(pitch_words, content_words(hit.quote)) >= limits.copy_summary_overlap:
            return hit
    return None


def _prompt_data(request: IdeateRequest) -> dict[str, object]:
    profile = request.profile
    variety = set(request.variety_niche_ids)
    return {
        "student": {
            "skills": profile.skills,
            "interests": profile.interests,
            "goal": profile.goal,
            "compute": profile.compute,
            "team_size": profile.team_size,
            "total_hours": profile.total_hours,
        },
        "wish": request.wish,
        "niches": [
            {
                "id": niche.id, "name": niche.name, "trend": niche.trend_label, "products": niche.size,
                "terms": niche.top_terms[:6], "for_variety": niche.id in variety,
            }
            for niche in request.niches
        ],
        "gaps": [
            {
                "niche_id": gap.niche_id,
                "niche_name": gap.niche_name,
                "description": gap.description,
                "evidence_ids": gap.evidence_ids,
                "complaints": gap.complaint_count,
                "products_addressing_it": gap.supply_count,
            }
            for gap in request.gaps
        ],
        "previous_ideas": [{"ref": idea.ref, "title": idea.title, "pitch": idea.pitch} for idea in request.previous],
        "dropped_reasons": request.dropped_reasons,
    }


async def ideate(request: IdeateRequest, tracer: Tracer) -> IdeasPayload:
    prompt = load_prompt("ideator", IDEATOR_VERSION)
    run_id = request.run_id
    niche_of = {evidence_id: gap.niche_id for gap in request.gaps for evidence_id in gap.evidence_ids}
    niche_ids = {niche.id for niche in request.niches}
    total_hours = request.profile.total_hours
    step_input = {"prompt": prompt.ref, "round": request.round, "n": request.n, "gaps": len(request.gaps)}

    async with tracer.step(run_id, "ideator", "decision", tool="ideate", input=step_input, parent_step=request.parent_step) as root:
        kept: list[GeneratedIdea] = []
        dropped: list[dict[str, str]] = []

        def drop(idea: GeneratedIdea, reason: str, detail: str) -> None:
            IDEAS.labels(reason).inc()
            dropped.append({"ref": idea.ref, "title": idea.title, "reason": reason, "detail": detail})

        if not niche_of:  # nothing to cite, so every idea would be dropped: do not spend a model call
            root.set(output={"kept": [], "dropped": [], "note": "no gap evidence supplied"})
            return IdeasPayload(run_id=run_id, profile=request.profile, ideas=[], parent_step=request.parent_step)

        reply, _ = await llm_json(
            agent="ideator",
            system=prompt.system,
            user=prompt.render(n=request.n, round=request.round, total_hours=f"{total_hours:g}", data=data_block(_prompt_data(request))),
            schema=IdeatorOutput,
            run_id=run_id,
            parent_step=root.step_id,
            max_tokens=min(8000, 400 + 350 * request.n),
            temperature=0.6,
        )

        seen_titles = {title_key(idea.title) for idea in request.previous}
        candidates: list[GeneratedIdea] = []
        for position, draft in enumerate(reply.ideas, start=1):
            cited = list(dict.fromkeys(draft.gap_evidence_ids))
            idea = GeneratedIdea(
                ref=f"r{request.round}i{position}",
                title=one_line(draft.title, 120),
                pitch=one_line(draft.pitch, 600),
                target_user=one_line(draft.target_user, 200),
                core_features=[one_line(feature, 160) for feature in draft.core_features[:6]],
                niche_id=draft.niche_id if draft.niche_id in niche_ids else niche_of.get(cited[0]) if cited else None,
                gap_evidence_ids=cited,
                est_hours=draft.est_hours,
            )
            unknown = [evidence_id for evidence_id in cited if evidence_id not in niche_of]
            if not idea.title or not idea.pitch:
                drop(idea, "empty", "no title or pitch")
            elif not cited:
                drop(idea, "no_evidence", "cites no gap evidence")
            elif unknown:
                drop(idea, "unknown_evidence", f"cites evidence that was not supplied: {', '.join(unknown[:3])}")
            elif draft.est_hours <= 0:
                drop(idea, "no_hours", "no usable hours estimate")
            elif draft.est_hours > total_hours:
                drop(idea, "over_hours", f"needs {draft.est_hours:g} hours, the student has {total_hours:g}")
            elif title_key(idea.title) in seen_titles:
                drop(idea, "repeat", "same title as an earlier idea")
            else:
                seen_titles.add(title_key(idea.title))
                candidates.append(idea)

        # A renamed copy of an existing product is not an idea. Ask the knowledge base what is already there.
        limit = asyncio.Semaphore(LIMITS.concurrency)

        async def existing(idea: GeneratedIdea) -> EvidenceItem | None:
            async with limit:
                hits = await kb.search(
                    tracer, run_id, "ideator", f"{idea.title}. {idea.pitch}",
                    kinds=["product"], top_k=LIMITS.copy_top_k, parent_step=root.step_id,
                )
            return copy_of(idea, hits)

        for idea, original in zip(candidates, await asyncio.gather(*(existing(idea) for idea in candidates)), strict=True):
            if original is not None:
                drop(idea, "copy", f"near-identical to {original.card_name or original.card_id} ({original.evidence_id})")
            elif len(kept) < request.n:
                IDEAS.labels("kept").inc()
                kept.append(idea)
        root.set(output={"kept": [idea.ref for idea in kept], "dropped": dropped})
    return IdeasPayload(run_id=run_id, profile=request.profile, ideas=kept, parent_step=request.parent_step)
