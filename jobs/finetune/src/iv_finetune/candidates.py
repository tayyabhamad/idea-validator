"""Candidate ideas, their evidence and their computed features.

An idea is formed from one card (sometimes with a second one), in the project's own words: the
card's cleaned summary, problem and customer, never the raw fetched text. Each card is the
starting point of at most one idea, so two ideas never share their main card.

The order of candidates depends only on the seed and the cards, so a later run with a larger
budget continues the same sequence (resumable).

Features: the names come from the rubric (`features:` in `rubrics/<dimension>@v<n>.yaml`). Those
that depend only on the evidence are computed here the way the rubric describes them. Those
that the validators (M9) compute from files this offline job does not have (effort components,
risk rules, the analyst's trends and gaps) are drawn from the ranges in `config.yaml`, once per
idea, so the examples cover the whole range of each feature.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ivcommon.schemas import EvidenceItem, IdeaCard

from .cards import LocalIndex, platforms_of
from .common import DIMENSIONS, one_line, stable_hash

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
Search = Callable[[str, int, Sequence[str]], list[EvidenceItem]]


@dataclass
class Candidate:
    idea_id: str
    title: str
    text: str
    scenario: str
    source_card_ids: list[str]
    profile: dict[str, Any]
    order: int
    scope: str = "base"
    risk_features: dict[str, Any] | None = None
    facts: dict[str, Any] = field(default_factory=dict)  # per-idea feature values, drawn once


def usable_cards(cards: Sequence[IdeaCard], settings: Mapping[str, Any]) -> list[IdeaCard]:
    """Cards allowed in a fine-tuning set: not from an excluded source, and with something to say."""
    excluded = {str(name).lower() for name in settings.get("exclude_sources") or []}
    kept = []
    for card in cards:
        if any(platform.lower() in excluded for platform in platforms_of(card)):
            continue
        if card.summary.strip() or card.problem.strip() or card.text.strip():
            kept.append(card)
    return sorted(kept, key=lambda card: card.id)


def _sentence(text: str, limit: int = 300) -> str:
    flat = one_line(text)
    first = _SENTENCE.split(flat)[0] if flat else ""
    return first[:limit].rstrip()


def _end(text: str) -> str:
    text = one_line(text)
    return text if not text or text[-1] in ".!?" else text + "."


def _base_text(card: IdeaCard, templates: Mapping[str, str]) -> str:
    summary = _end(card.summary or _sentence(card.text))
    parts = [summary]
    problem = one_line(card.problem)
    if problem and problem.lower().rstrip(".") not in summary.lower():
        parts.append(_end(templates["problem"].format(problem=problem.rstrip("."))))
    if card.customer.strip():
        parts.append(_end(templates["customer"].format(customer=one_line(card.customer))))
    return " ".join(part for part in parts if part)


def _draw_facts(rng: random.Random, scope: str, profile: Mapping[str, Any], settings: Mapping[str, Any]) -> dict[str, Any]:
    """Feature values that M9 computes from files this job does not have. One draw per idea."""
    low, high = settings["effort_hours"][scope]
    effort = float(round(rng.uniform(low, high)))
    total = float(profile["hours_per_week"]) * float(profile["weeks_available"]) * float(profile["team_size"])
    trend = rng.choice(["rising", "flat", "flat", "saturated"])
    growth = {"rising": rng.uniform(0.08, 0.25), "flat": rng.uniform(-0.02, 0.05), "saturated": rng.uniform(-0.1, 0.0)}[trend]
    needs_gpu = scope == "large" and rng.random() < 0.5
    return {
        "effort_hours": effort,
        "total_hours": total,
        "hours_margin_ratio": round((total - effort) / total, 3) if total > 0 else -1.0,
        "skill_coverage": rng.choice([0.0, 0.25, 0.5, 0.5, 0.75, 1.0]),
        "compute_fit": 0 if needs_gpu and profile.get("compute") == "laptop" else 1,
        "trend_growth": round(growth, 3),
        "trend_score": {"rising": 1.0, "flat": 0.5, "saturated": 0.3}[trend],
        "n_new_skills": rng.choice([0, 1, 1, 2, 3]),
        "interest_overlap": rng.choice([0.0, 0.33, 0.5, 0.67, 1.0]),
        "cv_value": round(rng.uniform(0.1, 0.9), 2),
        "n_concerns": rng.choice([0, 0, 0, 1]),
    }


def form_candidates(cards: Sequence[IdeaCard], settings: Mapping[str, Any], seed: int) -> Iterator[Candidate]:
    """An endless-until-exhausted stream of candidate ideas, in a stable order."""
    pool = usable_cards(cards, settings)
    products = [card for card in pool if card.kind == "product"]
    complaints = [card for card in pool if card.kind == "complaint"]
    random.Random(f"{seed}:products").shuffle(products)
    random.Random(f"{seed}:complaints").shuffle(complaints)
    with_customer = [card for card in products if card.customer.strip()]
    scenarios = list(settings["scenarios"])
    templates = settings["templates"]
    profiles = list(settings["profiles"])
    next_product, next_complaint, order = 0, 0, 0
    while next_product < len(products) or next_complaint < len(complaints):
        scenario = scenarios[order % len(scenarios)]
        if scenario == "complaint" and next_complaint >= len(complaints):
            scenario = "card"
        if scenario != "complaint" and next_product >= len(products):
            scenario = "complaint"
        if scenario == "complaint":
            primary = complaints[next_complaint]
            next_complaint += 1
        else:
            primary = products[next_product]
            next_product += 1
        rng = random.Random(f"{seed}:{primary.id}")
        sources = [primary.id]
        scope = "base"
        risk_features: dict[str, Any] | None = None
        if scenario == "complaint":
            problem = one_line(primary.problem or primary.summary or _sentence(primary.text))
            text = _end(templates["complaint"].format(problem=problem.rstrip(".")))
            if primary.customer.strip():
                text += " " + _end(templates["customer"].format(customer=one_line(primary.customer)))
        else:
            text = _base_text(primary, templates)
        if scenario == "mashup":
            others = [card for card in with_customer if card.id != primary.id and not set(card.niche_tags) & set(primary.niche_tags)]
            others = others or [card for card in with_customer if card.id != primary.id]
            if others:
                other = rng.choice(others)
                sources.append(other.id)
                text = _end(primary.summary or _sentence(primary.text)) + " " + _end(
                    templates["mashup"].format(customer=one_line(other.customer))
                )
        elif scenario == "small_scope":
            scope = "small"
            text += " " + _end(templates["scope"].format(scope=rng.choice(list(settings["small_scopes"]))))
        elif scenario == "large_scope":
            scope = "large"
            text += " " + _end(templates["scope"].format(scope=rng.choice(list(settings["large_scopes"]))))
        elif scenario == "risky":
            modifier = rng.choice(list(settings["risk_modifiers"]))
            text += " " + _end(str(modifier["text"]))
            risk_features = dict(modifier["features"])
        text = one_line(text)
        if len(text) < 20:
            continue  # the card says too little to make an idea
        profile = dict(rng.choice(profiles))
        profile["user_id"] = "ft"
        yield Candidate(
            idea_id="ft_" + stable_hash(scenario, *sources),
            title=text[:70].rstrip(),
            text=text,
            scenario=scenario,
            source_card_ids=sources,
            profile=profile,
            order=order,
            scope=scope,
            risk_features=risk_features,
            facts=_draw_facts(rng, scope, profile, settings),
        )
        order += 1


def evidence_mode(candidate: Candidate, dimension: str, settings: Mapping[str, Any]) -> str:
    modes = list(settings["evidence_modes"][dimension])
    return str(modes[(candidate.order + DIMENSIONS.index(dimension)) % len(modes)])


def evidence_for(
    candidate: Candidate, dimension: str, index: LocalIndex, settings: Mapping[str, Any], search: Search | None = None
) -> tuple[str, list[EvidenceItem]]:
    """(mode, evidence items) for one (idea, dimension) pair. `search` is the running knowledge
    base when there is one; otherwise the local index retrieves."""
    mode = evidence_mode(candidate, dimension, settings)
    rng = random.Random(f"{candidate.idea_id}:{dimension}:evidence")
    limit = int(settings.get("max_evidence", 6))
    find: Search = search or (lambda query, top_k, kinds: index.search(query, top_k, kinds))
    if mode == "offtopic":
        return mode, index.unrelated(candidate.text, rng.randint(2, 4), rng)
    if mode == "thin":
        return mode, find(candidate.text, rng.randint(1, 2), ())
    if mode == "crowded":
        items = find(candidate.text, limit, ("product",))
    elif mode == "complaints":
        items = find(candidate.text, limit, ("complaint",))
    else:
        items = []
    return mode, items or find(candidate.text, limit, ())


def features_for(
    dimension: str,
    rubric: Mapping[str, Any],
    candidate: Candidate,
    evidence: Sequence[EvidenceItem],
    index: LocalIndex,
    settings: Mapping[str, Any],
) -> dict[str, Any]:
    """The features the rubric lists for this dimension. A name this job cannot fill is left out,
    as the rubric allows ("a feature that could not be computed is left out")."""
    cards = {item.card_id: index.cards.get(item.card_id) for item in evidence}
    kinds = {card_id: (card.kind if card else next(i.kind for i in evidence if i.card_id == card_id)) for card_id, card in cards.items()}
    platforms: set[str] = set()
    for item in evidence:
        card = cards.get(item.card_id)
        platforms.update(platforms_of(card) if card else [item.source])
    similarity = index.card_similarity(candidate.text, ("product",))
    strong = settings.get("strong_competitor") or {}
    products = [card_id for card_id, kind in kinds.items() if kind == "product"]
    competitors = [
        card_id for card_id in products if similarity.get(card_id, 0.0) >= float(settings.get("competitor_similarity", 0.12))
    ]

    def is_strong(card_id: str) -> bool:
        card = cards.get(card_id)
        if card is None:
            return False
        return (
            (card.funding_usd or 0) >= float(strong.get("funding_usd", 1e6))
            or card.stage in (strong.get("stages") or [])
            or max(card.signals.values(), default=0.0) >= float(strong.get("signal", 1000))
        )

    n_complaints = sum(1 for kind in kinds.values() if kind == "complaint")
    computed: dict[str, Any] = {
        "n_cards": len(kinds),
        "n_platforms": len(platforms),
        "n_complaints": n_complaints,
        "n_competitors": len(competitors),
        "n_strong_competitors": sum(1 for card_id in competitors if is_strong(card_id)),
        "max_similarity": round(max(similarity.values(), default=0.0), 2),
        "n_duplicates": sum(1 for value in similarity.values() if value >= float(settings.get("duplicate_similarity", 0.8))),
        "n_unmet_complaints": n_complaints,
        "n_gaps": min(3, (n_complaints + 1) // 2),
        "n_blockers": 0,
        "platform_dependency": 0,
        "private_data": 0,
        **candidate.facts,
        **(candidate.risk_features or {}),
    }
    return {name: computed[name] for name in rubric.get("features") or [] if name in computed}
