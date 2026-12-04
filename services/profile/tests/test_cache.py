"""The Redis cache: hits and misses are visible, and verdict keys carry every version that matters."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient
from iv_profile.services.cache import verdict_cache_key
from prometheus_client import REGISTRY
from redis.exceptions import ConnectionError as RedisConnectionError

IDEA = "A browser extension that turns lecture recordings into flashcards."


def counted(result: str) -> float:
    return REGISTRY.get_sample_value("iv_cache_requests_total", {"result": result}) or 0.0


def test_miss_then_hit_is_reported_in_the_body_and_counted(client: TestClient) -> None:
    hits, misses = counted("hit"), counted("miss")

    miss = client.get("/cache/verdict:abc:u_1:p1:r1:w1:m11@v1")
    assert miss.status_code == 200
    assert miss.json() == {"key": "verdict:abc:u_1:p1:r1:w1:m11@v1", "hit": False, "value": None}

    value = {"verdict": "GO", "score": 73.5, "scores": [{"dimension": "risk", "score": 3.5}]}
    assert client.put("/cache/verdict:abc:u_1:p1:r1:w1:m11@v1", json=value).status_code == 200

    hit = client.get("/cache/verdict:abc:u_1:p1:r1:w1:m11@v1").json()
    assert hit["hit"] is True and hit["value"] == value
    assert (counted("hit") - hits, counted("miss") - misses) == (1, 1)

    metrics = client.get("/metrics").text
    assert 'iv_cache_requests_total{result="hit"}' in metrics and 'iv_cache_requests_total{result="miss"}' in metrics


def test_ttl_is_applied_and_bounded(client: TestClient, redis: fakeredis.FakeRedis) -> None:
    assert client.put("/cache/retrieval:idx7:q1", json=["card_1#c0"], params={"ttl": 90}).json() == {"key": "retrieval:idx7:q1", "ttl": 90}
    assert 0 < redis.ttl("cache:retrieval:idx7:q1") <= 90
    client.put("/cache/no-ttl-given", json="plain string")
    assert redis.ttl("cache:no-ttl-given") == 24 * 3600  # entries never live for ever
    assert client.get("/cache/no-ttl-given").json()["value"] == "plain string"
    assert client.put("/cache/k", json=1, params={"ttl": 0}).status_code == 422


def test_cache_entries_live_under_their_own_prefix(client: TestClient, redis: fakeredis.FakeRedis) -> None:
    """A cache key can never read or overwrite another module's Redis key (events, budgets, rate limits)."""
    redis.set("budget:run_1", "not a cache entry")
    assert client.get("/cache/budget:run_1").json()["hit"] is False
    client.put("/cache/budget:run_1", json={"x": 1})
    assert redis.get("budget:run_1") == "not a cache entry"


def test_a_cache_that_is_down_reads_as_a_miss_and_refuses_writes(
    client: TestClient, redis: fakeredis.FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*args: object, **kwargs: object) -> None:
        raise RedisConnectionError("redis is down")

    monkeypatch.setattr(redis, "get", down)
    monkeypatch.setattr(redis, "set", down)
    errors = counted("error")
    assert client.get("/cache/any-key").json() == {"key": "any-key", "hit": False, "value": None}
    assert counted("error") - errors == 1
    assert client.put("/cache/any-key", json={"a": 1}).status_code == 503


def test_verdict_key_holds_text_hash_user_and_all_four_versions() -> None:
    key = verdict_cache_key(IDEA, "u_12", 3, "r1", "w1", "m11@v1")
    prefix, text_hash, user, profile, rubrics, weights, engine = key.split(":")
    assert (prefix, user, profile, rubrics, weights, engine) == ("verdict", "u_12", "p3", "r1", "w1", "m11@v1")
    assert len(text_hash) == 32 and IDEA not in key
    assert key == verdict_cache_key(f"  {IDEA}\n", "u_12", 3, "r1", "w1", "m11@v1")  # spacing does not matter


@pytest.mark.parametrize(
    "changed",
    [
        {"profile_version": 4},
        {"rubrics_version": "r2"},
        {"weights_version": "w2"},
        {"engine_version": "m11@v2"},
        {"user_id": "u_13"},
        {"idea_text": IDEA + " For medical students."},
    ],
)
def test_verdict_key_changes_when_any_part_changes(changed: dict[str, object]) -> None:
    base = {"idea_text": IDEA, "user_id": "u_12", "profile_version": 3, "rubrics_version": "r1",
            "weights_version": "w1", "engine_version": "m11@v1"}
    assert verdict_cache_key(**{**base, **changed}) != verdict_cache_key(**base)  # type: ignore[arg-type]


def test_verdict_key_endpoint_follows_the_profile_version(client: TestClient, user_id: str) -> None:
    """The orchestrator asks for the key; it never builds one. Editing the profile makes old verdicts unreachable."""
    ask = {"idea_text": IDEA, "user_id": user_id, "rubrics_version": "r1", "weights_version": "w1", "engine_version": "m11@v1"}
    before = client.post("/cache/verdict-key", json=ask).json()["key"]
    assert before == verdict_cache_key(IDEA, user_id, 1, "r1", "w1", "m11@v1")
    client.put(f"/cache/{before}", json={"verdict": "GO"})

    client.put(f"/profiles/{user_id}", json={"hours_per_week": 4})  # version 1 -> 2
    after = client.post("/cache/verdict-key", json=ask).json()["key"]
    assert after != before and ":p2:" in after
    assert client.get(f"/cache/{after}").json()["hit"] is False
    assert client.get(f"/cache/{before}").json()["hit"] is True


def test_verdict_key_endpoint_follows_the_rubric_version(client: TestClient, user_id: str) -> None:
    ask = {"idea_text": IDEA, "user_id": user_id, "weights_version": "w1", "engine_version": "m11@v1"}
    r1 = client.post("/cache/verdict-key", json={**ask, "rubrics_version": "r1"}).json()["key"]
    r2 = client.post("/cache/verdict-key", json={**ask, "rubrics_version": "r2"}).json()["key"]
    assert r1 != r2 and ":r1:" in r1 and ":r2:" in r2


def test_verdict_key_endpoint_fills_in_versions_that_are_left_out(client: TestClient, user_id: str) -> None:
    key = client.post("/cache/verdict-key", json={"idea_text": IDEA, "user_id": user_id}).json()["key"]
    assert key == verdict_cache_key(IDEA, user_id, 1, "r1", "w1", "m11@v1")  # settings and config/verdict.yaml
    explicit = client.post("/cache/verdict-key", json={"idea_text": IDEA, "user_id": user_id, "profile_version": 9}).json()["key"]
    assert ":p9:" in explicit
    assert client.post("/cache/verdict-key", json={"idea_text": IDEA, "user_id": "u_missing"}).status_code == 404
