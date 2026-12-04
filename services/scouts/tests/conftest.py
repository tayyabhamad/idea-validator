"""Shared fixtures: the tool layer and the knowledge base as the scouts see them, both mocked."""

from __future__ import annotations

import dataclasses
import inspect
import json
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import fakeredis
import httpx
import pytest
import respx
from iv_scouts import main
from iv_scouts.config import ScoutsConfig, load_config
from iv_scouts.runner import Scouts

from ivcommon.settings import settings
from ivcommon.trace import Tracer

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 4)


class Reply(dict):
    """A complete FetchResponse body, as opposed to a payload that becomes its `data`."""


class World:
    """Answers POST tools/fetch, GET tools/sources, POST kb/raw and POST kb/ingest/run."""

    today = TODAY

    def __init__(self, router: respx.MockRouter) -> None:
        self.fetches: list[dict[str, Any]] = []  # every FetchRequest the tool layer received
        self.raw: list[dict[str, Any]] = []  # every raw item the knowledge base received
        self.batches: list[int] = []
        self.ingests = 0
        self.token = False  # does the tool layer hold a Product Hunt token?
        self.kb_status = 200
        self.rules: list[tuple[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self.sleeps: list[float] = []
        router.post(f"{settings.tools_url}/fetch").mock(side_effect=self._fetch)
        router.get(f"{settings.tools_url}/sources").mock(side_effect=self._sources)
        router.post(f"{settings.kb_url}/raw").mock(side_effect=self._raw)
        router.post(f"{settings.kb_url}/ingest/run").mock(side_effect=self._ingest)

    # ------------------------------------------------------------------ set-up helpers
    @staticmethod
    def load(name: str) -> Any:
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    def on(self, needle: str, reply: Any) -> None:
        """When a fetched URL contains `needle`, answer with `reply`. The newest rule wins.

        `reply` is a payload (it becomes `data`), a Reply, an httpx.Response, an exception to
        raise, or a function of the FetchRequest body that returns one of those.
        """
        self.rules.insert(0, (needle, reply))

    @staticmethod
    def page(data: Any, **fields: Any) -> Reply:
        return Reply(status=200, content_type="application/json", data=data, **fields)

    @staticmethod
    def blocked(reason: str, status: int = 0) -> Reply:
        return Reply(status=status, blocked=True, reason=reason)

    @staticmethod
    def status(code: int) -> Reply:
        return Reply(status=code, content_type="application/json", data={"message": "error"})

    # ------------------------------------------------------------------ what was asked
    def urls(self, needle: str = "") -> list[str]:
        return [body["url"] for body in self.fetches if needle in body["url"]]

    @staticmethod
    def query(url: str) -> dict[str, str]:
        return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}

    def kinds(self, source: str) -> list[str]:
        return [item["kind"] for item in self.raw if item["source"] == source]

    def tool_calls(self, tool: str = "fetch") -> list[dict[str, Any]]:
        return [record for record in self.traces if record["kind"] == "tool_call" and record["tool"] == tool]

    # ------------------------------------------------------------------ the mocked services
    @staticmethod
    def _empty(url: str) -> Any:
        host = urlsplit(url).hostname or ""
        if host == "hn.algolia.com":
            return {"hits": [], "nbHits": 0, "nbPages": 0, "page": 0}
        if host == "api.github.com":
            return {"total_count": 0, "incomplete_results": False, "items": []}
        if host == "api.producthunt.com":
            return {"data": {"posts": {"edges": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}
        return Reply(status=404, content_type="application/json", data={"message": "Not Found"})

    async def _fetch(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.fetches.append(body)
        reply = next((answer for needle, answer in self.rules if needle in body["url"]), None)
        if reply is None:
            reply = self._empty(body["url"])
        if callable(reply):
            reply = reply(body)
            if inspect.isawaitable(reply):
                reply = await reply
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        if not isinstance(reply, Reply):
            reply = Reply(status=200, content_type="application/json", data=reply)
        return httpx.Response(200, json={"url": body["url"], **reply})

    def _sources(self, _: httpx.Request) -> httpx.Response:
        auth = "configured" if self.token else "missing"
        return httpx.Response(200, json={"domains": {"api.producthunt.com": {"methods": ["GET", "POST"], "auth": auth}}})

    def _raw(self, request: httpx.Request) -> httpx.Response:
        if self.kb_status != 200:
            return httpx.Response(self.kb_status, json={"detail": "kb is down"})
        items = json.loads(request.content)["items"]
        self.raw.extend(items)
        self.batches.append(len(items))
        return httpx.Response(200, json={"accepted": len(items), "queued": len(items)})

    def _ingest(self, _: httpx.Request) -> httpx.Response:
        self.ingests += 1
        return httpx.Response(200, json={"run_id": "ing_1", "seen": len(self.raw), "added": len(self.raw)})


def make_scouts(world: World, cfg: ScoutsConfig) -> Scouts:
    """Scouts whose tracer records into `world.traces` and whose pauses are noted, not slept."""

    def collect(request: httpx.Request) -> httpx.Response:
        world.traces.append(json.loads(request.content))
        return httpx.Response(202)

    async def no_sleep(seconds: float) -> None:
        world.sleeps.append(seconds)

    tracer = Tracer("scouts")
    tracer._redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    tracer._http = httpx.AsyncClient(transport=httpx.MockTransport(collect))
    return Scouts(cfg, tracer=tracer, sleep=no_sleep, today=TODAY)


@pytest.fixture
def world() -> Iterator[World]:
    with respx.mock(assert_all_called=False) as router:
        yield World(router)


@pytest.fixture
def cfg() -> ScoutsConfig:
    """config/scouts.yaml, without the retry pauses of the HTTP helper."""
    return dataclasses.replace(load_config(), tools_retries=0, kb_retries=0)


@pytest.fixture
def tune(cfg: ScoutsConfig) -> Callable[..., ScoutsConfig]:
    """Change settings of one source: tune("github", repo_pages_per_month=20)."""

    def change(source: str, **values: Any) -> ScoutsConfig:
        return dataclasses.replace(cfg, sources={**cfg.sources, source: {**cfg.sources[source], **values}})

    return change


@pytest.fixture
def build(world: World) -> Callable[[ScoutsConfig], Scouts]:
    return lambda config: make_scouts(world, config)


@pytest.fixture
def scouts(world: World, cfg: ScoutsConfig) -> Scouts:
    return make_scouts(world, cfg)


@pytest.fixture
async def api(scouts: Scouts) -> AsyncIterator[httpx.AsyncClient]:
    main.set_scouts(scouts)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://scouts") as client:
        yield client
    main.set_scouts(None)
