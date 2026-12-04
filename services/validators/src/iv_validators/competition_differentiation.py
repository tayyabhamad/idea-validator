"""Competition and differentiation scorer: who already does this, and what gap is left open?

Returns two scores and fills the duplicate gate's fact: near-duplicate products for the same user.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from typing import Any

from ivcommon.schemas import DuplicateHit, EvidenceItem, Gap, IdeaCard, IdeaInput, ScorerResult, VerdictFacts

from .base import Run, interleave, unique
from .text import name_ratio, similarity, tokens

SCORER = "competition_differentiation"


@dataclass
class Product:
    """One product card found by retrieval, with what was computed about it."""

    card_id: str
    name: str
    url: str
    similarity: float = 0.0  # idea-to-card text similarity, 0 to 1
    strength: float = 0.0  # 0 to 1 from stage, funding and popularity
    summary_similarity: float = 0.0
    name_ratio: float = 0.0
    same_user: bool = True
    quotes: list[str] = field(default_factory=list)


def queries(idea: IdeaInput) -> list[tuple[str, list[str] | None, int | None]]:
    """(query, kinds filter, top_k): similar products, products with a similar name, unmet complaints."""
    return [
        (f"{idea.title}. {idea.text}", ["product"], 10),
        (idea.title or idea.text, ["product"], 5),
        (f"what is missing or frustrating in existing tools: {idea.text or idea.title}", ["complaint"], None),
    ]


def _log_scale(value: float, low: float, high: float) -> float:
    """0 at `low`, 1 at `high`, a straight line on a log scale in between."""
    if value <= low:
        return 0.0
    return min(1.0, (math.log10(value) - math.log10(low)) / (math.log10(high) - math.log10(low)))


def strength(card: IdeaCard | None, config: dict[str, Any]) -> float:
    """How strong a competitor is: the highest of stage, funding and popularity, each 0 to 1.
    A product whose stage says it has stopped (dead, archived, inactive) stays weak whatever it once had."""
    if card is None:
        return float(config["unknown_strength"])
    values: list[float] = []
    stage = "_".join(card.stage.lower().split())
    if stage in config["stage_strength"]:
        values.append(float(config["stage_strength"][stage]))
        if values[0] < 0.2:
            return values[0]
    if card.funding_usd:
        values.append(_log_scale(card.funding_usd, 1e4, 1e7))
    popularity = max((card.signals.get(name, 0.0) for name in config["popularity_signals"]), default=0.0)
    if popularity > 0:
        values.append(_log_scale(popularity, 10, 1e4))
    return round(max(values), 3) if values else float(config["unknown_strength"])


def build_products(
    idea: IdeaInput, items: list[EvidenceItem], cards: dict[str, IdeaCard], config: dict[str, Any]
) -> list[Product]:
    """Group product evidence by card and compute similarity, strength and the duplicate signals."""
    idea_words = tokens(f"{idea.title} {idea.text}")
    products: dict[str, Product] = {}
    for item in items:
        product = products.setdefault(item.card_id, Product(card_id=item.card_id, name=item.card_name or item.card_id, url=item.url))
        product.quotes.append(item.quote)
    for product in products.values():
        card = cards.get(product.card_id)
        if card is not None:
            product.name, product.url = card.name or product.name, card.url or product.url
        described = " ".join([product.name, *(product.quotes), *([card.summary, card.problem] if card else [])])
        summary = card.summary if card and card.summary else max(product.quotes, key=len, default="")
        product.similarity = similarity(idea_words, tokens(described))
        product.summary_similarity = similarity(idea_words, tokens(summary))
        product.name_ratio = name_ratio(idea.title, product.name)
        product.strength = strength(card, config)
        # "For the same user": if the card names its customer, the idea must mention that customer.
        product.same_user = not (card and card.customer.strip()) or bool(tokens(card.customer) & idea_words)
    return sorted(products.values(), key=lambda p: p.similarity, reverse=True)


def find_duplicates(products: list[Product], config: dict[str, Any]) -> list[DuplicateHit]:
    """Products with a very similar name or summary for the same user."""
    limits = config["duplicate"]
    return [
        DuplicateHit(name=product.name, url=product.url, card_id=product.card_id)
        for product in products
        if product.same_user
        and (
            product.name_ratio >= float(limits["name_ratio"])
            or product.summary_similarity >= float(limits["summary_similarity"])
        )
    ]


def compute_features(
    idea: IdeaInput,
    products: list[Product],
    complaints: list[EvidenceItem],
    gaps: list[Gap] | None,
    duplicates: list[DuplicateHit],
    settings: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Features for competition and for differentiation."""
    config = settings["competition"]
    idea_words = tokens(f"{idea.title} {idea.text}")
    competitors = [p for p in products if p.similarity >= float(config["similar_min"])]
    strong = [p for p in competitors if p.strength >= float(config["strong_min"])]
    closest = max((p.similarity for p in products), default=0.0)
    shared = {
        "max_similarity": closest,
        "n_duplicates": len(duplicates),
        "duplicates": [hit.name for hit in duplicates],
    }
    competition = {
        "n_competitors": len(competitors),
        "n_strong_competitors": len(strong),
        "n_products_found": len(products),
        "top_competitors": [
            {"name": p.name, "similarity": p.similarity, "strength": p.strength} for p in competitors[:5]
        ],
        **shared,
    }

    complaint_words: dict[str, set[str]] = {}
    for item in complaints:
        complaint_words.setdefault(item.card_id, set()).update(tokens(item.quote))
    unmet = [
        card_id for card_id, words in complaint_words.items()
        if similarity(idea_words, words) >= float(config["complaint_min"])
    ]
    matching = None if gaps is None else [
        gap for gap in gaps
        if similarity(idea_words, tokens(gap.description)) >= float(settings["analyst"]["gap_match_min"])
    ]
    differentiation = {
        "n_unmet_complaints": len(unmet),
        # None means the analyst did not answer: the rubric's feature score leaves the term out.
        "n_gaps": None if matching is None else len(matching),
        "gaps": [gap.description[:160] for gap in (matching or [])[:3]],
        **shared,
    }
    return competition, differentiation


async def run(ctx: Run) -> ScorerResult:
    idea, config = ctx.request.idea, ctx.settings["competition"]
    niche_task = asyncio.create_task(ctx.match_niches())
    found = await asyncio.gather(*(ctx.search(query, kinds=kinds, top_k=top_k) for query, kinds, top_k in queries(idea)))
    niches = await niche_task
    evidence = unique([item for items in found for item in items])
    product_items = [item for item in evidence if item.kind == "product"]
    complaint_items = [item for item in evidence if item.kind == "complaint"]

    card_ids = list(dict.fromkeys(item.card_id for item in product_items))[: int(config["card_lookups"])]
    gaps_task = asyncio.create_task(ctx.gaps([niche.id for niche in niches])) if niches is not None else None
    looked_up = await asyncio.gather(*(ctx.card(card_id) for card_id in card_ids))
    gaps = await gaps_task if gaps_task is not None else None
    cards = {card_id: card for card_id, card in zip(card_ids, looked_up, strict=True) if card is not None}

    products = build_products(idea, product_items, cards, config)
    duplicates = find_duplicates(products, config)
    competition, differentiation = compute_features(idea, products, complaint_items, gaps, duplicates, ctx.settings)

    scores = await asyncio.gather(
        ctx.judge("competition", product_items, competition),
        ctx.judge("differentiation", interleave(complaint_items, product_items), differentiation),
    )
    return ScorerResult(
        scorer="competition_differentiation", scores=list(scores),
        facts=VerdictFacts(duplicates=duplicates), evidence=evidence,
    )

