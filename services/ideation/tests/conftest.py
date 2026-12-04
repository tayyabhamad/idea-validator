"""Shared fixtures: the knowledge base and the tool layer mocked with respx, and a quiet tracer. No network."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import respx

import ivcommon.trace

KB = "http://kb:8000"
TOOLS = "http://tools:8000"


class Upstreams:
    """Stand-ins for kb POST /search and tools POST /llm. Every request body is kept for the assertions."""

    def __init__(self, router: respx.MockRouter) -> None:
        self.router = router
        self.searches: list[dict[str, Any]] = []
        self.llm_calls: list[dict[str, Any]] = []

    @staticmethod
    def hit(evidence_id: str, name: str, quote: str, kind: str = "product") -> dict[str, Any]:
        return {
            "evidence_id": evidence_id, "card_id": evidence_id.split("#")[0], "quote": quote, "source": "hackernews",
            "url": f"https://example.org/{evidence_id}", "card_name": name, "kind": kind,
        }

    def search(self, results: Callable[[dict[str, Any]], list[dict[str, Any]] | httpx.Response]) -> None:
        def reply(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.searches.append(body)
            found = results(body)
            return found if isinstance(found, httpx.Response) else httpx.Response(200, json={"items": found})

        self.router.post(f"{KB}/search").mock(side_effect=reply)

    def llm(self, answer: Callable[[dict[str, Any]], dict[str, Any] | httpx.Response]) -> None:
        def reply(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.llm_calls.append(body)
            data = answer(body)
            return data if isinstance(data, httpx.Response) else httpx.Response(200, json={"data": data, "model": "test-model"})

        self.router.post(f"{TOOLS}/llm").mock(side_effect=reply)

    def user_prompt(self, index: int = 0) -> str:
        return str(self.llm_calls[index]["messages"][1]["content"])

    def system_prompt(self, index: int = 0) -> str:
        return str(self.llm_calls[index]["messages"][0]["content"])


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Traces go to stdout only, and no recorded-response directory leaks in from the environment."""
    monkeypatch.setattr(ivcommon.trace, "settings", dataclasses.replace(ivcommon.trace.settings, agentops_url="", redis_url=""))
    monkeypatch.delenv("LLM_REPLAY_DIR", raising=False)
    monkeypatch.delenv("LLM_RECORD_DIR", raising=False)


@pytest.fixture
def upstreams() -> Iterator[Upstreams]:
    with respx.mock(assert_all_called=False) as router:
        yield Upstreams(router)
