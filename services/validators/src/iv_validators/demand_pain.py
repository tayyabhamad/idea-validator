"""Demand and pain scorer: do many independent sources show the same recurring problem?

Fills the evidence gate's facts: `n_sources` (distinct cards with distinct URLs) and `n_platforms`.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ivcommon.schemas import EvidenceItem, IdeaInput, Niche, ScorerResult, VerdictFacts

from .base import Run, n_cards, unique

SCORER = "demand_pain"


def queries(idea: IdeaInput) -> list[tuple[str, list[str] | None]]:
    """(query, kinds filter): complaints about the problem, then anything that shows the need."""
    return [
        (f"problems and complaints: {idea.text or idea.title}", ["complaint"]),
        (f"{idea.title}. {idea.text}", None),
    ]


def source_facts(evidence: list[EvidenceItem]) -> tuple[int, int]:
    """Independent sources are distinct cards with distinct URLs; platforms are the source names."""
    url_of_card: dict[str, str] = {}
    for item in evidence:
        url_of_card.setdefault(item.card_id, item.url or item.card_id)
    return len(set(url_of_card.values())), len({item.source for item in evidence if item.source})


def compute_features(evidence: list[EvidenceItem], niche: Niche | None, trend_scores: dict[str, float]) -> dict[str, Any]:
    features: dict[str, Any] = {
        "n_cards": n_cards(evidence),
        "n_platforms": len({item.source for item in evidence if item.source}),
        "n_complaints": n_cards([item for item in evidence if item.kind == "complaint"]),
        # None means "could not be computed": the rubric's feature score then leaves the term out.
        "trend_growth": None,
        "trend_score": None,
    }
    if niche is not None:
        features |= {
            "trend_growth": round(niche.trend_slope, 4),
            "trend_score": float(trend_scores.get(niche.trend_label, 0.5)),
            "trend_label": niche.trend_label,
            "niche": niche.name,
        }
    return features


async def run(ctx: Run) -> ScorerResult:
    idea = ctx.request.idea
    niche_task = asyncio.create_task(ctx.match_niches())
    found = await asyncio.gather(*(ctx.search(query, kinds=kinds) for query, kinds in queries(idea)))
    niches = await niche_task
    evidence = unique([item for items in found for item in items])
    niche = niches[0] if niches else None
    features = compute_features(evidence, niche, ctx.settings["demand"]["trend_scores"])
    score = await ctx.judge("demand_pain", evidence, features)
    n_sources, n_platforms = source_facts(evidence)
    return ScorerResult(
        scorer="demand_pain", scores=[score],
        facts=VerdictFacts(n_sources=n_sources, n_platforms=n_platforms), evidence=evidence,
    )
