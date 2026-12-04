"""HTTP tests for the knowledge-base service, on in-memory fakes and fakeredis."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from iv_kb import ingest
from iv_kb.kb import VERSION_KEY
from iv_kb.main import SEARCH_CACHE, Runtime, backend_down, build_app, cache_key

from ivcommon.schemas import RawItem, SearchRequest

LEDGERLY = ingest.card_id_for("ledgerly.app")
QUERY = {"query": "chasing late invoices for freelancers", "top_k": 5}


@pytest.fixture
async def seeded(client: httpx.AsyncClient, items: list[RawItem]) -> httpx.AsyncClient:
    """The service after the six sample raw items were posted and ingested."""
    body = {"items": [item.model_dump(mode="json") for item in items]}
    assert (await client.post("/raw", json=body)).json() == {"accepted": 6, "queued": 6}
    run = (await client.post("/ingest/run", json={})).json()
    assert (run["seen"], run["added"], run["merged"], run["dropped"]) == (6, 4, 2, 0)
    return client


def cache_count(result: str) -> float:
    return SEARCH_CACHE.labels(result)._value.get()


# --------------------------------------------------------------------------- intake and ingestion


async def test_health(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health")).json() == {"status": "ok", "service": "kb"}


async def test_ingest_run_twice_adds_nothing(seeded: httpx.AsyncClient, items: list[RawItem]) -> None:
    again = (await seeded.post("/ingest/run")).json()  # no body: the configured batch limit applies
    assert (again["seen"], again["added"], again["merged"], again["chunks"]) == (0, 0, 0, 0)
    body = {"items": [item.model_dump(mode="json") for item in items]}
    assert (await seeded.post("/raw", json=body)).json() == {"accepted": 6, "queued": 0}
    assert (await seeded.post("/ingest/run", json={"limit": 50})).json()["seen"] == 0
    assert (await seeded.get("/stats")).json()["cards"] == 4


async def test_raw_items_are_validated(client: httpx.AsyncClient) -> None:
    assert (await client.post("/raw", json={"items": [{"source": "hn", "title": "no id or url"}]})).status_code == 422
    assert (await client.post("/ingest/run", json={"limit": 0})).status_code == 422


# --------------------------------------------------------------------------- search and citations


async def test_evidence_ids_resolve_through_lookup(seeded: httpx.AsyncClient) -> None:
    found = (await seeded.post("/search", json=QUERY)).json()
    assert found["items"] and found["n_cards"] >= 2 and found["n_platforms"] >= 2
    evidence_ids = [item["evidence_id"] for item in found["items"]]
    assert all(e.split("#c")[0] == item["card_id"] for e, item in zip(evidence_ids, found["items"], strict=True))

    lookup = (await seeded.post("/cards/lookup", json={"ids": [*evidence_ids, LEDGERLY, "card_nope#c0", "card_nope"]})).json()
    assert lookup["missing"] == ["card_nope#c0", "card_nope"]
    for item in found["items"]:
        resolved = lookup["found"][item["evidence_id"]]
        assert (resolved["quote"], resolved["card_id"], resolved["url"]) == (item["quote"], item["card_id"], item["url"])
    assert lookup["found"][LEDGERLY]["evidence_id"] == f"{LEDGERLY}#c0"  # a card id resolves to its c0 chunk
    assert lookup["found"][LEDGERLY]["card_name"] == "Ledgerly"


async def test_search_filters_over_http(seeded: httpx.AsyncClient) -> None:
    async def cards(**filters: Any) -> set[str]:
        response = await seeded.post("/search", json={"query": "invoices", "top_k": 20, "filters": filters})
        return {item["card_name"] for item in response.json()["items"]}

    assert await cards(kinds=["complaint"]) == {"Why is chasing late invoices still so painful?"}
    assert await cards(sources=["yc"]) == {"Ledgerly"}
    assert await cards(sources=["github"]) == {"acme/kubecost-lite"}
    assert await cards(date_from="2026-01-01", date_to="2026-03-31") == {"Ledgerly"}
    assert await cards(niches=["n_42"]) == set()


async def test_invalid_search_is_rejected(client: httpx.AsyncClient) -> None:
    assert (await client.post("/search", json={"query": ""})).status_code == 422
    assert (await client.post("/search", json={"query": "x", "top_k": 500})).status_code == 422


async def test_repeated_query_is_a_cache_hit_until_the_index_version_changes(
    seeded: httpx.AsyncClient, runtime: Runtime
) -> None:
    hits, misses = cache_count("hit"), cache_count("miss")
    first = (await seeded.post("/search", json=QUERY)).json()
    second = (await seeded.post("/search", json={**QUERY, "run_id": "run_7"})).json()  # run_id is not part of the key
    assert (first["cache_hit"], second["cache_hit"]) == (False, True)
    assert second["items"] == first["items"]
    assert (cache_count("hit") - hits, cache_count("miss") - misses) == (1, 1)
    assert (await seeded.post("/search", json={**QUERY, "top_k": 6})).json()["cache_hit"] is False  # another request

    await runtime.redis().incr(VERSION_KEY)  # the index changed
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is False
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is True
    assert "iv_kb_search_cache_total" in (await seeded.get("/metrics")).text


async def test_the_same_search_asked_at_once_runs_once(
    seeded: httpx.AsyncClient, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agents of one run ask overlapping questions at the same moment: duplicates join the first."""
    import asyncio
    import time

    calls: list[str] = []
    real_search = runtime.kb.search

    def slow_search(request: SearchRequest) -> object:
        calls.append(request.query)
        time.sleep(0.15)
        return real_search(request)

    monkeypatch.setattr(runtime.kb, "search", slow_search)
    joined, misses = cache_count("joined"), cache_count("miss")
    same = [seeded.post("/search", json={**QUERY, "run_id": f"run_{n}"}) for n in range(3)]
    other = seeded.post("/search", json={**QUERY, "top_k": 4})
    replies = [reply.json() for reply in await asyncio.gather(*same, other)]

    assert len(calls) == 2  # one for the three identical requests, one for the different one
    assert replies[0]["items"] == replies[1]["items"] == replies[2]["items"] and replies[0]["items"]
    assert (cache_count("joined") - joined, cache_count("miss") - misses) == (2, 2)
    assert runtime.inflight == {}
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is True  # stored once it finished


async def test_a_failed_search_is_not_kept_in_flight(
    seeded: httpx.AsyncClient, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(request: SearchRequest) -> object:
        raise ConnectionError("qdrant is down")

    monkeypatch.setattr(runtime.kb, "search", broken)
    assert (await seeded.post("/search", json=QUERY)).status_code == 503
    assert runtime.inflight == {}
    monkeypatch.undo()
    assert (await seeded.post("/search", json=QUERY)).status_code == 200


async def test_ingestion_and_niche_updates_bump_the_index_version(
    seeded: httpx.AsyncClient, runtime: Runtime
) -> None:
    version = (await seeded.get("/stats")).json()["index_version"]
    assert version == "1"
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is False

    await seeded.post("/ingest/run")  # nothing pending: the index did not change, the cache stays valid
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is True

    new = RawItem(source="hn", external_id="hn-9", title="Show HN: Dunning – late invoice reminders",
                  url="https://dunning.example", text="Automatic reminders for freelancers chasing late invoices.")
    await seeded.post("/raw", json={"items": [new.model_dump(mode="json")]})
    assert (await seeded.post("/ingest/run")).json()["added"] == 1
    after = (await seeded.post("/search", json=QUERY)).json()
    assert after["cache_hit"] is False and "Dunning" in {item["card_name"] for item in after["items"]}

    assert (await seeded.put("/cards/niches", json={"assignments": {LEDGERLY: "n_fintech"}})).json() == {"updated": 1}
    assert (await seeded.get("/stats")).json()["index_version"] == "3"
    assert (await seeded.post("/search", json=QUERY)).json()["cache_hit"] is False


def test_cache_key_contains_the_index_version() -> None:
    request = SearchRequest(query="q")
    assert cache_key("7", request).startswith("kb:search:v7:")
    assert cache_key("7", request) != cache_key("8", request)
    assert cache_key("7", request) == cache_key("7", SearchRequest(query="q", run_id="run_1"))


async def test_search_works_without_redis(kb: Any, items: list[RawItem]) -> None:
    class Down:
        def __getattr__(self, name: str) -> Any:
            raise ConnectionError("redis is down")

    transport = httpx.ASGITransport(app=build_app(Runtime(kb=kb, redis=Down())))
    async with httpx.AsyncClient(transport=transport, base_url="http://kb") as http:
        await http.post("/raw", json={"items": [item.model_dump(mode="json") for item in items]})
        assert (await http.post("/ingest/run")).json()["added"] == 4
        for _ in range(2):
            body = (await http.post("/search", json=QUERY)).json()
            assert body["items"] and body["cache_hit"] is False
        assert (await http.get("/stats")).json()["index_version"] == ""


async def test_search_with_a_run_id_emits_a_tool_call_trace(seeded: httpx.AsyncClient, runtime: Runtime) -> None:
    records = runtime.tracer.records  # type: ignore[attr-defined]
    await seeded.post("/search", json=QUERY)
    assert records == []  # no run id, no trace
    body = (await seeded.post("/search", json={**QUERY, "run_id": "run_42"})).json()
    assert len(records) == 1
    record = records[0]
    assert (record.run_id, record.agent, record.kind, record.tool) == ("run_42", "kb", "tool_call", "search_kb")
    assert record.input["query"] == QUERY["query"] and record.cache_hit is True
    assert record.output["evidence_ids"] == [item["evidence_id"] for item in body["items"]]


# --------------------------------------------------------------------------- cards


async def test_card_by_id(seeded: httpx.AsyncClient) -> None:
    card = (await seeded.get(f"/cards/{LEDGERLY}")).json()
    assert card["name"] == "Ledgerly" and {s["platform"] for s in card["sources"]} == {"hn", "yc"}
    assert (await seeded.get("/cards/card_00000000")).status_code == 404


async def test_cards_are_paged_and_filtered_by_kind(seeded: httpx.AsyncClient) -> None:
    everything = (await seeded.get("/cards")).json()
    assert everything["total"] == 4 and len(everything["items"]) == 4
    ids = [card["id"] for card in everything["items"]]
    assert ids == sorted(ids)
    page = (await seeded.get("/cards", params={"offset": 1, "limit": 2})).json()
    assert [card["id"] for card in page["items"]] == ids[1:3] and page["total"] == 4
    complaints = (await seeded.get("/cards", params={"kind": "complaint"})).json()
    assert complaints["total"] == 1 and complaints["items"][0]["kind"] == "complaint"
    assert (await seeded.get("/cards", params={"kind": "product"})).json()["total"] == 3
    assert (await seeded.get("/cards", params={"limit": 0})).status_code == 422


async def test_vectors_are_the_c0_vector_of_each_card(seeded: httpx.AsyncClient, runtime: Runtime) -> None:
    body = (await seeded.get("/cards/vectors")).json()
    assert body["total"] == 4 and len(body["items"]) == 4
    assert all(len(row["vector"]) == 384 for row in body["items"])
    by_card = {row["card_id"]: row["vector"] for row in body["items"]}
    assert by_card[LEDGERLY] == runtime.kb.index.dense_vectors([f"{LEDGERLY}#c0"])[f"{LEDGERLY}#c0"]
    page = (await seeded.get("/cards/vectors", params={"offset": 3, "limit": 5})).json()
    assert len(page["items"]) == 1


async def test_niche_assignments_update_cards_and_the_niche_filter(seeded: httpx.AsyncClient) -> None:
    body = {"assignments": {LEDGERLY: "n_fintech", "card_unknown": "n_fintech"}}
    assert (await seeded.put("/cards/niches", json=body)).json() == {"updated": 1}
    assert (await seeded.get(f"/cards/{LEDGERLY}")).json()["niche_id"] == "n_fintech"
    filtered = {"query": "invoices", "top_k": 20, "filters": {"niches": ["n_fintech"]}}
    items = (await seeded.post("/search", json=filtered)).json()["items"]
    assert items and {item["card_id"] for item in items} == {LEDGERLY}


# --------------------------------------------------------------------------- stats and readiness


async def test_stats_report_coverage_and_freshness(seeded: httpx.AsyncClient) -> None:
    stats = (await seeded.get("/stats")).json()
    assert (stats["cards"], stats["product_cards"], stats["pending_raw"]) == (4, 3, 0)
    assert stats["chunks"] > 4
    assert stats["by_source"] == {"hn": 2, "github": 1, "producthunt": 1}
    assert stats["by_kind"] == {"product": 3, "complaint": 1}
    assert stats["by_platform"] == {"hn": 3, "yc": 1, "github": 1, "producthunt": 1}
    assert stats["multi_platform_cards"] == 2 and stats["cards_with_niche"] == 0
    assert (stats["oldest_published_at"], stats["newest_published_at"]) == ("2025-06-01", "2026-05-02")
    assert stats["newest_fetched_at"] and stats["oldest_fetched_at"] and stats["last_ingestion_at"]
    assert stats["index_version"] == "1"


async def test_empty_knowledge_base(client: httpx.AsyncClient) -> None:
    stats = (await client.get("/stats")).json()
    assert (stats["cards"], stats["newest_fetched_at"], stats["index_version"]) == (0, None, "0")
    assert (await client.post("/search", json=QUERY)).json()["items"] == []
    assert (await client.get("/cards/vectors")).json() == {"items": [], "total": 0}


async def test_ready_is_false_when_a_dependency_is_down(client: httpx.AsyncClient, runtime: Runtime) -> None:
    assert (await client.get("/ready")).status_code == 200
    runtime.kb.repo.up = False  # type: ignore[attr-defined]
    response = await client.get("/ready")
    assert response.status_code == 503 and response.json() == {"ready": False, "service": "kb"}
    runtime.kb.repo.up = True  # type: ignore[attr-defined]
    runtime.kb.index.up = False  # type: ignore[attr-defined]
    assert (await client.get("/ready")).status_code == 503
    runtime.kb.index.up = True  # type: ignore[attr-defined]
    assert (await client.get("/ready")).status_code == 200


async def test_ready_is_false_until_start_up_succeeds(make_kb: Any) -> None:
    kb = make_kb()
    kb.repo.up = False
    transport = httpx.ASGITransport(app=build_app(Runtime(kb=kb)))
    async with httpx.AsyncClient(transport=transport, base_url="http://kb") as http:
        assert (await http.get("/ready")).status_code == 503
        kb.repo.up = True
        assert (await http.get("/ready")).status_code == 200  # start-up is retried by the readiness probe


async def test_a_back_end_that_is_down_is_a_503_not_a_crash(seeded: httpx.AsyncClient, runtime: Runtime) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("connection refused")

    runtime.kb.index.search = broken  # type: ignore[method-assign]
    response = await seeded.post("/search", json={"query": "anything new"})
    assert response.status_code == 503 and response.json()["detail"] == "backend unavailable: ConnectionError"
    runtime.kb.repo.stats = broken  # type: ignore[method-assign]
    runtime.kb.repo.get_cards = broken  # type: ignore[method-assign]
    assert (await seeded.get("/stats")).status_code == 503
    assert (await seeded.get(f"/cards/{LEDGERLY}")).status_code == 503


def test_only_connection_failures_count_as_a_back_end_that_is_down() -> None:
    import psycopg

    assert backend_down(psycopg.OperationalError("server closed the connection"))
    assert backend_down(TimeoutError()) and backend_down(ConnectionRefusedError())
    assert not backend_down(psycopg.DataError("bad value")) and not backend_down(ValueError("a bug"))
