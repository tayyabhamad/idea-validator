"""Rate limits: fixed windows in Redis, per user and per client address, stricter for starting runs."""

from __future__ import annotations

from typing import Any

import fakeredis
import httpx
import pytest
import respx
from iv_gateway import limits, store
from iv_gateway.auth import issue_token
from iv_gateway.config import Limit
from prometheus_client import REGISTRY
from redis.exceptions import ConnectionError as RedisConnectionError

PROFILE = "http://profile:8000"
ORCHESTRATOR = "http://orchestrator:8000"
IDEA_TEXT = "A browser extension that turns lecture recordings into flashcards."


def refused(bucket: str, subject: str) -> float:
    return REGISTRY.get_sample_value("iv_gateway_rate_limited_total", {"bucket": bucket, "subject": subject}) or 0.0


async def test_over_the_general_limit_is_429_with_retry_after(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], set_limits: Any
) -> None:
    set_limits(general=Limit(window_seconds=60, per_user=3, per_ip=100))
    upstream.get(f"{PROFILE}/ideas").respond(json=[])
    before = refused("general", "user")

    assert [(await api.get("/ideas", headers=auth)).status_code for _ in range(3)] == [200, 200, 200]
    blocked = await api.get("/ideas", headers=auth)

    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 60
    assert blocked.json() == {"detail": "too many requests", "retry_after": int(blocked.headers["retry-after"])}
    assert refused("general", "user") - before == 1
    assert 'iv_gateway_rate_limited_total{bucket="general",subject="user"}' in (await api.get("/metrics")).text

    someone_else = {"Authorization": f"Bearer {issue_token('u_omar', 60)}"}
    assert (await api.get("/ideas", headers=someone_else)).status_code == 200  # the limit is per user
    assert (await api.get("/health")).status_code == 200                      # probes are never limited


async def test_login_attempts_are_limited_per_client_address(
    api: httpx.AsyncClient, upstream: respx.MockRouter, set_limits: Any
) -> None:
    set_limits(general=Limit(window_seconds=60, per_user=100, per_ip=2))
    verify = upstream.post(f"{PROFILE}/users/verify").respond(401, json={"detail": "wrong email or password"})
    guess = {"email": "sana@example.com", "password": "guess"}

    assert [(await api.post("/auth/login", json=guess)).status_code for _ in range(3)] == [401, 401, 429]
    assert verify.call_count == 2  # the third guess never reached profile


async def test_starting_runs_has_its_own_stricter_limit(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], set_limits: Any
) -> None:
    set_limits(runs=Limit(window_seconds=60, per_user=1, per_ip=100))
    create_idea = upstream.post(f"{PROFILE}/ideas").respond(201, json={"id": "idea_1", "title": "T", "text": IDEA_TEXT, "latest_version": 1})
    upstream.post(f"{PROFILE}/runs").respond(201, json={})
    upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    upstream.get(f"{PROFILE}/ideas").respond(json=[])
    body = {"title": "Lecture flashcards", "text": IDEA_TEXT}

    assert (await api.post("/validate", headers=auth, json=body)).status_code == 200
    second = await api.post("/validate", headers=auth, json=body)
    assert second.status_code == 429 and "retry-after" in second.headers
    assert (await api.post("/discover", headers=auth, json={})).status_code == 429  # every kind of run shares the limit
    assert create_idea.call_count == 1                                              # the refused run created nothing
    assert (await api.get("/ideas", headers=auth)).status_code == 200                # reading is still allowed


async def test_client_address_is_read_from_the_entry_our_own_proxy_added(
    api: httpx.AsyncClient, upstream: respx.MockRouter, set_limits: Any
) -> None:
    set_limits(general=Limit(window_seconds=60, per_user=100, per_ip=1))
    upstream.post(f"{PROFILE}/users/verify").respond(401, json={"detail": "wrong email or password"})
    guess = {"email": "sana@example.com", "password": "guess"}

    async def attempt(forwarded: str) -> int:
        return (await api.post("/auth/login", json=guess, headers={"X-Forwarded-For": forwarded})).status_code

    assert await attempt("203.0.113.7") == 401
    assert await attempt("203.0.113.7") == 429
    assert await attempt("198.51.100.9, 203.0.113.7") == 429  # a made-up first entry does not reset the count
    assert await attempt("198.51.100.9") == 401              # a different client has its own window


async def test_window_resets_and_retry_after_is_the_time_left() -> None:
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    await limits.enforce(redis, "general", "user", "u_1", limit=1, window_seconds=60, now=1000.0)
    with pytest.raises(limits.RateLimited) as blocked:
        await limits.enforce(redis, "general", "user", "u_1", limit=1, window_seconds=60, now=1001.0)
    assert blocked.value.retry_after == 19  # the window that holds t=1001 ends at t=1020
    await limits.enforce(redis, "general", "user", "u_1", limit=1, window_seconds=60, now=1020.0)  # new window
    assert 0 < await redis.ttl("rl:general:user:u_1:17") <= 61  # counters expire with their window
    await redis.aclose()


async def test_requests_pass_when_redis_cannot_count_them(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    class Down:
        def pipeline(self) -> Any:
            raise RedisConnectionError("redis is down")

        async def ping(self) -> bool:
            raise RedisConnectionError("redis is down")

    store.configure(Down())
    upstream.get(f"{PROFILE}/ideas").respond(json=[])
    assert (await api.get("/ideas", headers=auth)).status_code == 200
    assert (await api.get("/ready")).status_code == 503  # but the pod reports itself not ready
