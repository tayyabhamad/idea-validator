"""Hybrid search: dense + BM25 prefetch, RRF fusion, cross-encoder rerank, evidence ids for citations."""

from __future__ import annotations

from collections.abc import Sequence

from ivcommon.schemas import (
    CardLookupResponse,
    EvidenceItem,
    IdeaCard,
    SearchFilters,
    SearchRequest,
    SearchResponse,
)

from .config import KBConfig
from .ingest import evidence_id_for, passage_text, platforms_of, published_ts
from .interfaces import Chunk, Embedder, Filters, Repository, Reranker, VectorIndex


def to_filters(filters: SearchFilters) -> Filters:
    return Filters(
        sources=tuple(filters.sources or ()),
        niches=tuple(filters.niches or ()),
        kinds=tuple(filters.kinds or ()),
        ts_from=published_ts(filters.date_from),
        ts_to=published_ts(filters.date_to),
    )


def evidence(card: IdeaCard, chunk: Chunk, score: float | None = None) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=chunk.evidence_id,
        card_id=card.id,
        quote=chunk.text,
        source=card.source,
        url=card.url,
        retrieved_at=card.fetched_at,  # when the source page was fetched
        card_name=card.name,
        kind=card.kind,
        published_at=card.published_at,
        rank_score=None if score is None else round(score, 6),
    )


def search(
    repo: Repository,
    index: VectorIndex,
    embedder: Embedder,
    reranker: Reranker,
    config: KBConfig,
    request: SearchRequest,
) -> SearchResponse:
    query = " ".join(request.query.split())
    candidates = max(request.top_k, config.rerank_candidates) if request.rerank else request.top_k * 2
    hits = index.search(
        embedder.embed_query(query),
        to_filters(request.filters),
        limit=candidates,
        prefetch_limit=max(config.prefetch_limit, candidates),
    )
    chunks = repo.get_chunks(hit.evidence_id for hit in hits)
    cards = repo.get_cards(hit.card_id for hit in hits)
    # A vector whose row is gone (the two stores drifted) is not evidence: skip it.
    rows = [
        (cards[hit.card_id], chunks[hit.evidence_id], hit.score)
        for hit in hits
        if hit.evidence_id in chunks and hit.card_id in cards
    ]
    if request.rerank and rows:
        scores = reranker.rerank(query, [passage_text(card.name, chunk) for card, chunk, _ in rows])
        rows = [
            (card, chunk, score)
            for (card, chunk, _), score in sorted(zip(rows, scores, strict=True), key=lambda pair: -pair[1])
        ]
    items: list[EvidenceItem] = []
    per_card: dict[str, int] = {}
    for card, chunk, score in rows:
        if per_card.get(card.id, 0) >= config.max_chunks_per_card:
            continue
        per_card[card.id] = per_card.get(card.id, 0) + 1
        items.append(evidence(card, chunk, score))
        if len(items) == request.top_k:
            break
    return SearchResponse(
        items=items,
        n_cards=len(per_card),
        n_platforms=len({platform for card_id in per_card for platform in platforms_of(cards[card_id])}),
    )


def lookup(repo: Repository, ids: Sequence[str]) -> CardLookupResponse:
    """Resolve card ids (their c0 chunk) and evidence ids to evidence items."""
    wanted = {i: (i if "#c" in i else evidence_id_for(i, 0)) for i in ids}
    chunks = repo.get_chunks(wanted.values())
    cards = repo.get_cards(chunk.card_id for chunk in chunks.values())
    response = CardLookupResponse()
    for asked, evidence_id in wanted.items():
        chunk = chunks.get(evidence_id)
        if chunk is not None and chunk.card_id in cards:
            response.found[asked] = evidence(cards[chunk.card_id], chunk)
        else:
            response.missing.append(asked)
    return response
