"""What the endpoints do: recompute everything, and match free text to niches."""

from __future__ import annotations

import asyncio
import logging
import re

from prometheus_client import Counter
from pydantic import Field

from ivcommon.clients import ServiceError, llm_json
from ivcommon.schemas import Model, Niche
from ivcommon.trace import Tracer

from . import kb
from .config import AnalystConfig
from .pipeline import Analysis, analyse
from .prompts import data_block, load_prompt
from .repository import Repository
from .terms import stems

log = logging.getLogger("iv_analyst")

RECOMPUTES = Counter("iv_analyst_recomputes_total", "Recompute runs", ["status"])
NICHE_NAMES = Counter("iv_analyst_niche_names_total", "Niche names by where they came from", ["source"])

_NAME_CHARS = re.compile(r"[^A-Za-z0-9&\- ]+")


class NoCardsError(RuntimeError):
    """The knowledge base has no product cards with vectors, so there is nothing to cluster."""


class NicheName(Model):
    name: str


class NicheMatchRequest(Model):
    """Body of POST /niches/match. Not in the shared schemas, so it is defined here."""

    text: str = ""
    interests: list[str] = Field(default_factory=list)
    top_k: int = Field(default=3, ge=1, le=20)
    run_id: str = ""
    parent_step: int | None = None


# --------------------------------------------------------------------------- naming


def clean_name(raw: str) -> str | None:
    """Accept a model-written name only if it is 2 to 4 plain words."""
    name = " ".join(_NAME_CHARS.sub(" ", raw).split())
    return name if 2 <= len(name.split()) <= 4 and len(name) <= 48 else None


async def model_name(niche: Niche, samples: list[str], run_id: str, parent_step: int | None) -> str | None:
    """One bulk-tier call. Any failure returns None and the term-based name stays."""
    prompt = load_prompt("niche_namer")
    try:
        reply, _ = await llm_json(
            agent="analyst",
            system=prompt.system,
            user=prompt.render(data=data_block({"distinctive_words": niche.top_terms, "product_names": samples}, limit=80)),
            schema=NicheName,
            run_id=run_id,
            tier="bulk",
            parent_step=parent_step,
            max_tokens=40,
            temperature=0.0,
        )
    except Exception as exc:  # naming is optional: a refused, failed or invalid call must not stop the recompute
        log.info("niche %s keeps its term name: %s", niche.id, type(exc).__name__)
        return None
    return clean_name(reply.name)


async def name_niches(analysis: Analysis, cfg: AnalystConfig, run_id: str, parent_step: int | None) -> None:
    if not cfg.use_model_names:
        NICHE_NAMES.labels("terms").inc(len(analysis.niches))
        return
    limit = asyncio.Semaphore(max(1, cfg.naming_concurrency))

    async def one(niche: Niche) -> str | None:
        async with limit:
            return await model_name(niche, analysis.samples.get(niche.id, []), run_id, parent_step)

    asked = analysis.niches[: cfg.max_model_calls]
    taken = {niche.name.lower() for niche in analysis.niches}
    for niche, name in zip(asked, await asyncio.gather(*(one(niche) for niche in asked)), strict=True):
        if name and name.lower() not in taken:  # two niches never share a name: the later one keeps its terms
            taken.add(name.lower())
            niche.name = name
            NICHE_NAMES.labels("model").inc()
        else:
            NICHE_NAMES.labels("terms").inc()
    NICHE_NAMES.labels("terms").inc(max(0, len(analysis.niches) - len(asked)))
    names = {niche.id: niche.name for niche in analysis.niches}
    for gap in analysis.gaps:
        gap.niche_name = names[gap.niche_id]


# --------------------------------------------------------------------------- recompute


async def recompute(repo: Repository, cfg: AnalystConfig, tracer: Tracer, run_id: str) -> dict[str, int]:
    try:
        async with tracer.step(run_id, "analyst", "decision", tool="recompute", input={"config": cfg.version}) as root:
            async with tracer.step(run_id, "analyst", "tool_call", tool="kb.cards", parent_step=root.step_id) as span:
                cards = await kb.fetch_cards(cfg.page_size, cfg.max_cards)
                span.set(output={"cards": len(cards)})
            async with tracer.step(run_id, "analyst", "tool_call", tool="kb.vectors", parent_step=root.step_id) as span:
                vectors = await kb.fetch_vectors(cfg.page_size, cfg.max_cards)
                span.set(output={"vectors": len(vectors)})

            analysis = await asyncio.to_thread(analyse, cards, vectors, cfg)
            if not analysis.niches:
                raise NoCardsError("no product cards with vectors to cluster")
            await name_niches(analysis, cfg, run_id, root.step_id)

            async with tracer.step(run_id, "analyst", "tool_call", tool="kb.put_niches", parent_step=root.step_id) as span:
                updated = await kb.put_niches(analysis.assignments)
                span.set(output={"sent": len(analysis.assignments), "updated": updated})
            await repo.replace_all(analysis.niches, analysis.series, analysis.gaps)

            result = {"niches": len(analysis.niches), "gaps": len(analysis.gaps)}
            root.set(output={**result, "cards": len(cards), "assigned": len(analysis.assignments)})
    except Exception:
        RECOMPUTES.labels("failed").inc()
        raise
    RECOMPUTES.labels("ok").inc()
    return result


# --------------------------------------------------------------------------- match


async def _kb_shares(queries: list[str], cfg: AnalystConfig, run_id: str) -> dict[str, float]:
    """For each niche, the share of search hits (weighted by rank) that fall in it, averaged over the queries."""
    responses = await asyncio.gather(*(kb.search(query, cfg.match_search_top_k, run_id) for query in queries))
    ranked: list[list[str]] = []
    for response in responses:
        seen: list[str] = []
        for item in response.items:
            if item.card_id not in seen:
                seen.append(item.card_id)
        ranked.append(seen)

    card_ids = sorted({card_id for cards in ranked for card_id in cards})
    limit = asyncio.Semaphore(8)

    async def niche_of(card_id: str) -> str | None:
        async with limit:
            try:
                return await kb.card_niche(card_id)
            except ServiceError:
                return None

    niche_by_card = dict(zip(card_ids, await asyncio.gather(*(niche_of(card_id) for card_id in card_ids)), strict=True))
    shares: dict[str, float] = {}
    for cards in ranked:
        weights = [1 / (rank + 1) for rank in range(len(cards))]
        for card_id, weight in zip(cards, weights, strict=True):
            niche_id = niche_by_card.get(card_id)
            if niche_id:
                shares[niche_id] = shares.get(niche_id, 0.0) + weight / sum(weights) / len(queries)
    return shares


async def match_niches(repo: Repository, cfg: AnalystConfig, tracer: Tracer, request: NicheMatchRequest) -> list[Niche]:
    """Niches closest to the text and interests: where kb search hits fall, plus shared words. No embedding model here."""
    interests = [interest.strip() for interest in request.interests if interest.strip()][: cfg.match_max_interests]
    queries = [query for query in (request.text.strip(), *interests) if query]
    niches = await repo.list_niches()
    if not queries or not niches:
        return []

    async with tracer.step(
        request.run_id, "analyst", "decision", tool="match", input={"queries": len(queries)}, parent_step=request.parent_step
    ) as root:
        shares: dict[str, float] = {}
        try:
            async with tracer.step(request.run_id, "analyst", "tool_call", tool="kb.search", parent_step=root.step_id):
                shares = await _kb_shares(queries, cfg, request.run_id)
        except ServiceError as exc:  # the knowledge base is down: fall back to word overlap alone
            log.warning("niche match without kb search: %s", exc.status)

        query_words = stems(" ".join(queries))
        matched: list[Niche] = []
        for niche in niches:
            niche_words = stems(" ".join([niche.name, *niche.top_terms]))
            overlap = len(query_words & niche_words) / len(query_words) if query_words else 0.0
            similarity = cfg.match_kb_weight * shares.get(niche.id, 0.0) + cfg.match_terms_weight * overlap
            if similarity > 0:
                matched.append(niche.model_copy(update={"similarity": round(min(1.0, similarity), 4)}))
        matched.sort(key=lambda niche: (-(niche.similarity or 0.0), niche.id))
        top = matched[: request.top_k]
        root.set(output={"niches": [niche.id for niche in top], "kb_used": bool(shares)})
    return top
