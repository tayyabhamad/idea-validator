"""Knowledge-base search (M6), traced as a tool call."""

from __future__ import annotations

from typing import Any

from ivcommon.clients import post
from ivcommon.schemas import EvidenceItem, SearchFilters, SearchRequest, SearchResponse
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import LIMITS
from .text import one_line


async def search(
    tracer: Tracer,
    run_id: str,
    agent: str,
    query: str,
    *,
    kinds: list[str] | None,
    top_k: int,
    parent_step: int | None,
) -> list[EvidenceItem]:
    request = SearchRequest(
        query=one_line(query, 2000) or "idea", top_k=top_k, filters=SearchFilters(kinds=kinds), run_id=run_id
    )
    step_input = {"query": request.query[:200], "kinds": kinds, "top_k": top_k}
    async with tracer.step(run_id, agent, "tool_call", tool="kb.search", input=step_input, parent_step=parent_step) as span:
        response = SearchResponse.model_validate(await post(f"{settings.kb_url}/search", request))
        span.set(output={"evidence_ids": [item.evidence_id for item in response.items]}, cache_hit=response.cache_hit)
    return response.items


def evidence_rows(items: list[EvidenceItem]) -> list[dict[str, Any]]:
    """What a prompt gets to see of each evidence item. It always travels inside the data block."""
    return [
        {
            "evidence_id": item.evidence_id,
            "name": item.card_name,
            "kind": item.kind,
            "source": item.source,
            "published": item.published_at.isoformat() if item.published_at else None,
            "quote": one_line(item.quote, LIMITS.quote_chars),
        }
        for item in items
    ]
