"""Shared fixtures: a fake Redis, a mocked internet and a tracer that records instead of sending."""

from __future__ import annotations

import itertools
import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any

import fakeredis
import httpx
import pytest
import respx
from iv_tools import main

from ivcommon.trace import Tracer


@dataclass
class Env:
    runtime: main.Runtime
    client: httpx.AsyncClient
    traces: list[dict[str, Any]] = field(default_factory=list)
    sleeps: list[float] = field(default_factory=list)

    def trace_kinds(self) -> list[str]:
        return [record["kind"] for record in self.traces]


_http: httpx.AsyncClient | None = None


def _outgoing() -> httpx.AsyncClient:
    """One outgoing client for the whole session: building its TLS context for every test is slow.

    respx answers every request before a connection is opened, so nothing is tied to one event loop.
    """
    global _http
    if _http is None:
        _http = httpx.AsyncClient(follow_redirects=False, max_redirects=5)
    return _http


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests decide which keys exist. Nothing from the developer's shell leaks in."""
    for name in ("GITHUB_TOKEN", "PRODUCTHUNT_TOKEN", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def web() -> Iterator[respx.MockRouter]:
    """Every outgoing request must be mocked. By default no host has a robots.txt (404 means allowed)."""
    with respx.mock(assert_all_called=False) as router:
        router.get(url__regex=r"^https://[^/]+/robots\.txt$", name="robots").respond(404)
        yield router


@pytest.fixture
async def env(web: respx.MockRouter) -> AsyncIterator[Env]:
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    traces: list[dict[str, Any]] = []
    sleeps: list[float] = []

    def collect(request: httpx.Request) -> httpx.Response:
        traces.append(json.loads(request.content))
        return httpx.Response(202)

    async def no_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    tracer = Tracer("tools")
    tracer._redis = redis
    tracer._http = httpx.AsyncClient(transport=httpx.MockTransport(collect))
    runtime = main.build_runtime(redis=redis, tracer=tracer, sleep=no_sleep, http=_outgoing())
    # Each fetch sees a clock 10 s later, so no test is rate limited by accident. Rate-limit tests set their own.
    ticks = itertools.count(1_000, 10)
    runtime.fetcher.clock = lambda: float(next(ticks))
    main.set_runtime(runtime)
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://tools") as client:
        yield Env(runtime=runtime, client=client, traces=traces, sleeps=sleeps)
    main.set_runtime(None)
    await tracer._http.aclose()
    await redis.aclose()
