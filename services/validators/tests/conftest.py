"""Shared fixtures. `stack` mocks every service the validators talk to (kb, analyst, scorer) with
respx and patches `llm_json`, so no test uses the network or a model. Traces are kept in memory."""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import respx
from iv_validators import feasibility_learning

from ivcommon.clients import LLMOutputError
from ivcommon.schemas import EvidenceItem, Gap, IdeaCard, LLMResponse, Niche, SearchResponse, TraceRecord
from ivcommon.trace import Tracer

IDEA = {
    "idea_id": "idea_7",
    "title": "ThreadDigest",
    "text": "A tool that turns a long GitHub issue thread into a short status summary for maintainers.",
}
PROFILE = {
    "user_id": "u_1", "skills": ["Python", "SQL"], "hours_per_week": 10, "weeks_available": 12, "team_size": 1,
    "compute": "laptop", "goal": "portfolio", "interests": ["NLP", "open source"],
}


def item(
    card_id: str, quote: str, *, kind: str = "product", source: str = "hackernews", chunk: int = 0, name: str = "",
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"{card_id}#c{chunk}", card_id=card_id, quote=quote, source=source,
        url=f"https://{source}.example/{card_id}", card_name=name or card_id, kind=kind, rank_score=1.0,
    )


POOL = [
    item("hn_1", "This issue has 240 comments. Can someone summarise where we are? I lose an hour every time.", kind="complaint"),
    item("hn_2", "As a maintainer I keep a private doc summarising long issue threads because nobody reads them.", kind="complaint"),
    item("gh_3", "We pin a manual summary comment on long GitHub issues and it goes stale within a week.", kind="complaint", source="github", chunk=1),
    item("ph_4", "IssueDigest summarises GitHub issue threads into a short status summary for open-source maintainers.", source="producthunt", name="IssueDigest"),
    item("ph_4", "Install the IssueDigest bot on a repository and it posts a digest every Monday.", source="producthunt", name="IssueDigest", chunk=1),
    item("gh_5", "triage-bot labels new GitHub issues and closes stale ones.", source="github", name="triage-bot"),
    item("yc_6", "Hosted continuous integration for mobile teams.", source="yc", name="ShipFast CI"),
]
CARDS = {
    "ph_4": IdeaCard(
        id="ph_4", name="IssueDigest", source="producthunt", url="https://producthunt.example/ph_4", stage="launched",
        summary="Turns long GitHub issue threads into a short status summary for maintainers.",
        customer="open-source maintainers", signals={"votes": 420},
    ),
    "gh_5": IdeaCard(
        id="gh_5", name="triage-bot", source="github", url="https://github.example/gh_5", stage="open_source",
        summary="A bot that labels and closes GitHub issues.", customer="maintainers", signals={"stars": 5200},
    ),
    "yc_6": IdeaCard(
        id="yc_6", name="ShipFast CI", source="yc", url="https://yc.example/yc_6", stage="funded",
        summary="Hosted continuous integration for mobile teams.", customer="mobile developers", funding_usd=2_000_000,
    ),
}
NICHES = [Niche(id="n_devtools", name="Developer tools", size=120, trend_slope=0.18, trend_label="rising", similarity=0.71)]
GAPS = [
    Gap(id="g_1", niche_id="n_devtools", niche_name="Developer tools", complaint_count=9, supply_count=1, score=0.8,
        description="Maintainers cannot follow long issue threads and want a short summary of the status."),
    Gap(id="g_2", niche_id="n_devtools", niche_name="Developer tools", complaint_count=4, supply_count=3, score=0.3,
        description="Flaky tests on continuous integration waste build minutes."),
]


class Stack:
    """The services around the validators, as mocks whose answers a test can change."""

    def __init__(self) -> None:
        self.pool: list[EvidenceItem] = list(POOL)
        self.cards: dict[str, IdeaCard] = dict(CARDS)
        self.niches: list[Niche] | None = list(NICHES)  # None: the analyst is down
        self.gaps: list[Gap] = list(GAPS)
        self.kb_status = 200
        self.model_scores: dict[str, float] = {}
        self.model_confidence = 0.8
        self.scorer_reply: Callable[[dict[str, Any]], httpx.Response] | None = None
        self.components: list[str] | Exception = LLMOutputError("effort_estimator: invalid output after retry")
        self.searches: list[dict[str, Any]] = []
        self.scored: list[dict[str, Any]] = []
        self.llm_calls: list[dict[str, Any]] = []

    # -- handlers
    def search(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.searches.append(body)
        if self.kb_status != 200:
            return httpx.Response(self.kb_status, text="kb is down")
        kinds = (body.get("filters") or {}).get("kinds")
        items = [found for found in self.pool if not kinds or found.kind in kinds][: body["top_k"]]
        return httpx.Response(200, json=SearchResponse(items=items).model_dump(mode="json"))

    def card(self, request: httpx.Request, card_id: str) -> httpx.Response:
        if card_id in self.cards:
            return httpx.Response(200, json=self.cards[card_id].model_dump(mode="json"))
        return httpx.Response(404, json={"detail": "not found"})

    def match(self, request: httpx.Request) -> httpx.Response:
        if self.niches is None:
            return httpx.Response(500, text="analyst is down")
        return httpx.Response(200, json=[niche.model_dump(mode="json") for niche in self.niches])

    def list_gaps(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[gap.model_dump(mode="json") for gap in self.gaps])

    def score(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.scored.append(body)
        if self.scorer_reply is not None:
            return self.scorer_reply(body)
        dimension = body["dimension"]
        return httpx.Response(200, json={
            "dimension": dimension, "score": self.model_scores.get(dimension, 4.0), "confidence": self.model_confidence,
            "evidence_ids": [body["evidence"][0]["evidence_id"]], "reason": f"model judgment for {dimension}",
            "rubric_version": f"{dimension}@v1", "model": "scorer-lora@v1",
        })

    async def llm_json(self, **kwargs: Any) -> Any:
        self.llm_calls.append(kwargs)
        if isinstance(self.components, Exception):
            raise self.components
        reply = {"components": self.components}
        return kwargs["schema"].model_validate(reply), LLMResponse(content=json.dumps(reply), model="deepseek/test")

    def scored_for(self, dimension: str) -> dict[str, Any]:
        return next(body for body in self.scored if body["dimension"] == dimension)


@pytest.fixture
def stack(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stack]:
    mocks = Stack()
    monkeypatch.setattr(feasibility_learning, "llm_json", mocks.llm_json)
    with respx.mock(assert_all_called=False) as router:
        router.post("http://kb:8000/search").mock(side_effect=mocks.search)
        router.get(url__regex=r"^http://kb:8000/cards/(?P<card_id>[^/?]+)$").mock(side_effect=mocks.card)
        router.post("http://analyst:8000/niches/match").mock(side_effect=mocks.match)
        router.get(host="analyst", path="/gaps").mock(side_effect=mocks.list_gaps)
        router.post("http://scorer:8000/score").mock(side_effect=mocks.score)
        yield mocks


@pytest.fixture(autouse=True)
def traces(monkeypatch: pytest.MonkeyPatch) -> list[TraceRecord]:
    records: list[TraceRecord] = []
    counter = itertools.count(1)

    async def emit(self: Tracer, record: TraceRecord) -> None:
        records.append(record)

    async def next_step(self: Tracer, run_id: str) -> int:
        return next(counter)

    monkeypatch.setattr(Tracer, "emit", emit)
    monkeypatch.setattr(Tracer, "next_step", next_step)
    monkeypatch.delenv("LLM_REPLAY_DIR", raising=False)
    monkeypatch.delenv("LLM_RECORD_DIR", raising=False)
    return records


@pytest.fixture
def body() -> dict[str, Any]:
    return {"run_id": "run_9", "idea": dict(IDEA), "profile": dict(PROFILE), "parent_step": 3}


@pytest.fixture
def make_item() -> Callable[..., EvidenceItem]:
    return item


@pytest.fixture
def pool() -> list[EvidenceItem]:
    return list(POOL)


@pytest.fixture
def cards() -> dict[str, IdeaCard]:
    return dict(CARDS)


@pytest.fixture
def gaps() -> list[Gap]:
    return list(GAPS)
