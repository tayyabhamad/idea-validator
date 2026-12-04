"""Calls to the knowledge base (M6). Every loop here is bounded."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from ivcommon.clients import call, get, post
from ivcommon.schemas import IdeaCard, SearchRequest, SearchResponse
from ivcommon.settings import settings


async def _pages(path: str, page_size: int, max_cards: int) -> AsyncIterator[list[dict[str, Any]]]:
    """Page through a kb listing, at most `max_cards` cards deep.

    When the reply carries a `total`, the offset counts cards and paging runs to that total, even
    past a page that came back short (a card with no vector yet is simply absent from its page).
    Without a `total`, paging stops at the first empty page.
    """
    offset = 0
    while offset < max_cards:
        page = await get(f"{settings.kb_url}{path}", params={"offset": offset, "limit": page_size}) or {}
        items = page.get("items") or []
        total = page.get("total")
        if isinstance(total, int):
            yield items
            offset += page_size
            if offset >= total:
                break
        elif items:
            yield items
            offset += len(items)
        else:
            break


async def fetch_cards(page_size: int, max_cards: int) -> list[IdeaCard]:
    cards: list[IdeaCard] = []
    async for items in _pages("/cards", page_size, max_cards):
        cards.extend(IdeaCard.model_validate(item) for item in items)
    return cards


async def fetch_vectors(page_size: int, max_cards: int) -> dict[str, list[float]]:
    """One vector per card (the vector of its first chunk)."""
    vectors: dict[str, list[float]] = {}
    async for items in _pages("/cards/vectors", page_size, max_cards):
        for item in items:
            vectors[str(item["card_id"])] = [float(value) for value in item["vector"]]
    return vectors


async def put_niches(assignments: dict[str, str], batch_size: int = 500) -> int:
    """Write niche ids back to the cards, in batches."""
    updated = 0
    card_ids = sorted(assignments)
    for start in range(0, len(card_ids), batch_size):
        batch = {card_id: assignments[card_id] for card_id in card_ids[start : start + batch_size]}
        reply = await call("PUT", f"{settings.kb_url}/cards/niches", json_body={"assignments": batch}) or {}
        updated += int(reply.get("updated", 0))
    return updated


async def search(query: str, top_k: int, run_id: str) -> SearchResponse:
    # No rerank: matching only needs to know which niches the hits fall in.
    request = SearchRequest(query=query[:2000], top_k=top_k, run_id=run_id, rerank=False)
    return SearchResponse.model_validate(await post(f"{settings.kb_url}/search", request))


async def card_niche(card_id: str) -> str | None:
    card = await get(f"{settings.kb_url}/cards/{card_id}", retries=0) or {}
    niche_id = card.get("niche_id")
    return str(niche_id) if niche_id else None
