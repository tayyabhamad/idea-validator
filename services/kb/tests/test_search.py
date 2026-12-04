"""Hybrid search: filters, rerank, evidence ids. Every test runs on the fake index and on QdrantIndex (local mode)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from iv_kb.kb import KnowledgeBase

from ivcommon.schemas import CardSource, IdeaCard, SearchFilters, SearchRequest

FETCHED = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def card(card_id: str, name: str, text: str, **fields: Any) -> tuple[str, IdeaCard]:
    source = fields.pop("source", "hn")
    sources = [CardSource(platform=p, url=f"https://{p}.test/{card_id}") for p in fields.pop("platforms", [source])]
    return card_id, IdeaCard(id=card_id, name=name, summary=text, text="", source=source, sources=sources,
                             url=f"https://{name.lower()}.test", fetched_at=FETCHED, **fields)


CARDS = [
    card("card_inv00001", "Ledgerly", "invoice reminders for freelancers", platforms=["hn", "yc"],
         published_at=date(2026, 3, 10), niche_id="n_fintech"),
    card("card_inv00002", "PayNudge", "invoice chasing bot for agencies", source="github",
         published_at=date(2025, 2, 1), niche_id="n_fintech"),
    card("card_inv00003", "BillBee", "invoice templates for contractors", source="yc",
         published_at=date(2024, 6, 30)),
    card("card_k8s00001", "KubeLens", "kubernetes cost dashboard", source="github",
         published_at=date(2026, 1, 5), niche_id="n_devtools"),
    card("card_cmp00001", "Late invoice pain", "why is every invoice tool so clunky", kind="complaint",
         published_at=date(2026, 5, 2)),
    card("card_nod00001", "Undated", "invoice scanner without a launch date", source="producthunt"),
]


@pytest.fixture
def loaded(make_kb: Callable[..., KnowledgeBase], any_index: Any) -> KnowledgeBase:
    kb = make_kb(any_index)
    kb.import_cards(CARDS)
    return kb


def found(kb: KnowledgeBase, query: str = "invoice", **filters: Any) -> set[str]:
    response = kb.search(SearchRequest(query=query, top_k=20, filters=SearchFilters(**filters)))
    return {item.card_id for item in response.items}


def test_no_filter_finds_every_matching_card(loaded: KnowledgeBase) -> None:
    assert found(loaded) >= {"card_inv00001", "card_inv00002", "card_inv00003", "card_cmp00001", "card_nod00001"}


def test_source_filter_matches_any_platform_of_the_card(loaded: KnowledgeBase) -> None:
    assert found(loaded, sources=["yc"]) == {"card_inv00001", "card_inv00003"}  # Ledgerly is on hn and yc
    assert found(loaded, sources=["github"]) == {"card_inv00002", "card_k8s00001"}
    assert found(loaded, sources=["github", "producthunt"]) == {"card_inv00002", "card_k8s00001", "card_nod00001"}
    assert found(loaded, sources=["reddit"]) == set()


def test_niche_filter(loaded: KnowledgeBase) -> None:
    assert found(loaded, niches=["n_fintech"]) == {"card_inv00001", "card_inv00002"}
    assert found(loaded, niches=["n_devtools", "n_fintech"]) == {"card_inv00001", "card_inv00002", "card_k8s00001"}


def test_kind_filter(loaded: KnowledgeBase) -> None:
    assert found(loaded, kinds=["complaint"]) == {"card_cmp00001"}
    assert "card_cmp00001" not in found(loaded, kinds=["product"])


def test_date_filter_is_inclusive_and_skips_undated_cards(loaded: KnowledgeBase) -> None:
    assert found(loaded, date_from=date(2026, 1, 1)) == {"card_inv00001", "card_k8s00001", "card_cmp00001"}
    assert found(loaded, date_to=date(2025, 2, 1)) == {"card_inv00002", "card_inv00003"}
    assert found(loaded, date_from=date(2025, 2, 1), date_to=date(2026, 1, 5)) == {"card_inv00002", "card_k8s00001"}
    assert found(loaded, date_from=date(2027, 1, 1)) == set()


def test_filters_combine(loaded: KnowledgeBase) -> None:
    assert found(loaded, sources=["github"], niches=["n_fintech"], kinds=["product"],
                 date_from=date(2025, 1, 1), date_to=date(2025, 12, 31)) == {"card_inv00002"}


def test_niche_assignment_reaches_the_index(loaded: KnowledgeBase) -> None:
    assert loaded.set_niches({"card_inv00003": "n_fintech", "card_missing": "n_fintech"}) == 1
    assert found(loaded, niches=["n_fintech"]) == {"card_inv00001", "card_inv00002", "card_inv00003"}


def test_evidence_items_carry_what_a_citation_needs(loaded: KnowledgeBase) -> None:
    response = loaded.search(SearchRequest(query="invoice reminders for freelancers", top_k=3))
    top = response.items[0]
    assert top.evidence_id == "card_inv00001#c0" and top.card_id == "card_inv00001"
    assert top.quote == "Ledgerly. invoice reminders for freelancers."
    assert (top.source, top.url, top.card_name, top.kind) == ("hn", "https://ledgerly.test", "Ledgerly", "product")
    assert top.published_at == date(2026, 3, 10) and top.retrieved_at == FETCHED
    assert top.rank_score == 1.0  # the fake reranker: every query word is in the quote
    assert len(response.items) == 3 and response.n_cards == 3
    assert all(item.evidence_id.startswith(item.card_id + "#c") for item in response.items)


def test_platform_and_card_counts(loaded: KnowledgeBase) -> None:
    response = loaded.search(SearchRequest(query="invoice", top_k=20, filters=SearchFilters(sources=["yc"])))
    assert (response.n_cards, response.n_platforms) == (2, 2)  # Ledgerly (hn, yc) and BillBee (yc)


def test_rerank_decides_the_order_and_can_be_switched_off(loaded: KnowledgeBase) -> None:
    reranked = loaded.search(SearchRequest(query="kubernetes cost dashboard invoice", top_k=5))
    assert reranked.items[0].card_id == "card_k8s00001"
    scores = [item.rank_score or 0.0 for item in reranked.items]
    assert scores == sorted(scores, reverse=True)
    calls = loaded.reranker.calls  # type: ignore[attr-defined]
    plain = loaded.search(SearchRequest(query="kubernetes cost dashboard invoice", top_k=5, rerank=False))
    assert loaded.reranker.calls == calls and plain.items  # type: ignore[attr-defined]


def test_at_most_two_chunks_of_one_card(make_kb: Callable[..., KnowledgeBase], any_index: Any) -> None:
    kb = make_kb(any_index)
    _, long_card = card("card_long0001", "Longform", "invoice essay")
    long_card.text = " ".join(f"invoice word{n}" for n in range(400))
    kb.import_cards([("longform.test", long_card), CARDS[1]])
    response = kb.search(SearchRequest(query="invoice", top_k=10))
    per_card = [item.card_id for item in response.items]
    assert per_card.count("card_long0001") == kb.config.max_chunks_per_card == 2
    assert response.n_cards == 2


def test_a_vector_without_a_row_is_not_returned(loaded: KnowledgeBase) -> None:
    loaded.repo.replace_chunks("card_inv00001", [])
    assert "card_inv00001" not in found(loaded)


def test_top_k_limits_the_result(loaded: KnowledgeBase) -> None:
    assert len(loaded.search(SearchRequest(query="invoice", top_k=2)).items) == 2
