"""A fake of every service the orchestrator calls, served through respx. Nothing reaches the network.

`world` is the one fixture the tests use. It holds the fakes' state (profile, ideas, stored steps,
budget, evidence, scorer behaviour, ...), a runtime wired to an in-memory tracer, and a few helpers.
The Verdict Engine fake runs the real engine code, so verdicts in these tests are real verdicts.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
import respx
from iv_orchestrator.config import Budgets, load_budgets
from iv_orchestrator.runtime import Runtime
from iv_verdict.config import load_rules
from iv_verdict.engine import decide

from ivcommon.schemas import RunEvent, RunStart, RunStatus, TraceRecord, VerdictRequest
from ivcommon.settings import settings
from ivcommon.trace import Tracer

RULES = load_rules()
GOOD_IDEA = (
    "A web app for university students that tracks shared flat expenses, splits bills automatically "
    "and reminds flatmates who have not paid."
)
VAGUE_IDEA = "Something clever with AI."


class RecordingTracer(Tracer):
    """Keeps trace records and live events in memory, in the form AgenticOps would store them."""

    def __init__(self) -> None:
        super().__init__("orchestrator-test")
        self.records: list[TraceRecord] = []
        self.events: list[RunEvent] = []
        self._steps = itertools.count(1)

    async def next_step(self, run_id: str) -> int:
        return next(self._steps)

    async def emit(self, record: TraceRecord) -> None:
        record.ts = datetime.now(UTC)
        self.records.append(TraceRecord.model_validate_json(record.model_dump_json()))  # as stored: through JSON

    async def event(self, run_id: str, event: RunEvent) -> None:
        self.events.append(event)

    def of(self, type_: str) -> list[RunEvent]:
        return [event for event in self.events if event.type == type_]

    def states(self) -> list[str]:
        return [event.message for event in self.of("state")]

    def tools(self, tool: str) -> list[TraceRecord]:
        return [record for record in self.records if record.tool == tool]


def evidence_item(card: str, source: str = "hackernews", chunk: int = 0) -> dict[str, Any]:
    return {
        "evidence_id": f"{card}#c{chunk}", "card_id": card, "quote": f"quote from {card}", "source": source,
        "url": f"https://example.test/{card}", "card_name": card, "kind": "product",
    }


def score(dimension: str, value: float, evidence: list[str], confidence: float = 0.8) -> dict[str, Any]:
    return {
        "dimension": dimension, "score": value, "confidence": confidence, "evidence_ids": evidence,
        "reason": f"{dimension} is {value}", "rubric_version": f"{dimension}@v1", "model": "fake",
    }


def generated(ref: str, title: str, hours: float = 60) -> dict[str, Any]:
    return {
        "ref": ref, "title": title, "pitch": f"{title}: a tool for students that tracks one thing well.",
        "target_user": "students", "core_features": ["tracking", "reminders"], "niche_id": "n1",
        "gap_evidence_ids": ["card_g#c0"], "est_hours": hours,
    }


class World:
    def __init__(self, budgets: Budgets) -> None:
        self.tracer = RecordingTracer()
        self.budgets = budgets
        self.rt = Runtime(budgets=budgets, tracer=self.tracer)
        self.router: respx.MockRouter = respx.mock  # replaced by the fixture's own router
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[tuple[str, str, Any]] = []
        # profile service
        self.profile: dict[str, Any] | None = {
            "user_id": "u_1", "skills": ["python"], "hours_per_week": 10, "weeks_available": 12, "team_size": 1,
            "goal": "course_project", "interests": ["student life"], "version": 3,
        }
        self.ideas: dict[str, dict[str, Any]] = {
            "idea_1": {"id": "idea_1", "user_id": "u_1", "title": "Flat expenses", "text": GOOD_IDEA, "latest_version": 1},
        }
        self.runs: dict[str, dict[str, Any]] = {}
        self.steps: dict[tuple[str, str], dict[str, Any]] = {}
        self.verdicts: list[dict[str, Any]] = []
        self.approvals: list[dict[str, Any]] = []
        self.turns: list[dict[str, Any]] = []
        self.cache: dict[str, Any] = {}
        # tool layer
        self.spent: dict[str, float] = {"tokens": 0, "pages": 0, "steps": 0, "cost_usd": 0.0}
        self.caps: dict[str, float] = {}
        self.extensions: list[dict[str, Any]] = []
        self.llm_requests: list[dict[str, Any]] = []
        self.llm_fails = False
        self.rewrite_text = "A web app for first-year students in shared flats that splits the rent and utility bills."
        # knowledge base and scouts
        self.evidence = [evidence_item(f"card_{n}", "github" if n % 2 else "hackernews") for n in range(1, 9)]
        self.evidence_after_scout = [evidence_item(f"card_{n}") for n in range(1, 11)]
        self.scouted = False
        self.ingested = False
        # critic
        self.input_allowed = True
        self.input_strips = ""  # a sentence the input rail removes from a text it allows
        self.guard_budget = "ask"
        self.supported: set[str] = set()
        # validators
        self.scorer_mode: dict[str, str] = {}
        self.scorer_calls: Counter[str] = Counter()
        self.scores = {"demand_pain": 4.0, "competition": 3.5, "differentiation": 3.5,
                       "feasibility": 4.0, "learning": 4.0, "risk": 4.0}
        self.facts: dict[str, Any] = {"n_sources": 5, "n_platforms": 2, "effort_hours": 80.0}
        self.in_flight = 0
        self.max_in_flight = 0
        self.searches_in_flight = 0
        self.max_searches_in_flight = 0
        self.verdict_fails = False
        self.verdict_failures_left = 0  # fail this many verdict calls, then work again
        # ideation and analyst
        self.objections: list[dict[str, Any]] = []
        self.objections_by_title: dict[str, list[dict[str, Any]]] = {}
        self.ideate_rounds: list[list[dict[str, Any]]] = []
        self.ideate_requests: list[dict[str, Any]] = []
        self.debate_objections: dict[str, list[dict[str, Any]]] = {}
        self.niches = [{"id": "n1", "name": "Student budgeting", "size": 40, "similarity": 0.8}]
        # Every niche the analyst knows: the matched one and others a run can add for variety.
        self.all_niches = [
            *self.niches,
            {"id": "n2", "name": "Music practice", "size": 30},
            {"id": "n3", "name": "Small shop stock", "size": 25},
            {"id": "n4", "name": "Clinic queues", "size": 20},
            {"id": "n5", "name": "Trail maps", "size": 15},
        ]
        self.gaps = [{"id": "g1", "niche_id": "n1", "description": "no bill reminders", "evidence_ids": ["card_g#c0"]}]

    # ------------------------------------------------------------------ helpers for tests
    async def run(self, kind: str, payload: dict[str, Any], run_id: str = "run_1", user_id: str = "u_1") -> RunStatus:
        await self.rt.start(RunStart(run_id=run_id, kind=kind, user_id=user_id, payload=payload))  # type: ignore[arg-type]
        return await self.rt.wait(run_id)

    async def validate(self, run_id: str = "run_1", idea_id: str = "idea_1", **payload: Any) -> RunStatus:
        return await self.run("validate", {"idea_id": idea_id, **payload}, run_id=run_id)

    def count(self, method: str, pattern: str) -> int:
        return sum(1 for m, path in self.calls if m == method and re.search(pattern, path))

    def sent(self, method: str, pattern: str) -> list[Any]:
        return [body for m, path, body in self.bodies if m == method and re.search(pattern, path)]

    def step(self, run_id: str, name: str) -> dict[str, Any] | None:
        return self.steps.get((run_id, name))

    # ------------------------------------------------------------------ wiring
    def install(self, router: respx.MockRouter) -> None:
        def add(method: str, base: str, pattern: str, handler: Any) -> None:
            def effect(request: httpx.Request, **groups: str) -> Any:
                body = json.loads(request.content) if request.content else None
                self.calls.append((method, request.url.path))
                self.bodies.append((method, request.url.path, body))
                return handler(request, body, **groups)

            router.route(method=method, url__regex=rf"^{re.escape(base)}{pattern}(\?.*)?$").mock(side_effect=effect)

        def add_async(method: str, base: str, pattern: str, handler: Any) -> None:
            async def effect(request: httpx.Request, **groups: str) -> Any:
                body = json.loads(request.content) if request.content else None
                self.calls.append((method, request.url.path))
                self.bodies.append((method, request.url.path, body))
                return await handler(request, body, **groups)

            router.route(method=method, url__regex=rf"^{re.escape(base)}{pattern}(\?.*)?$").mock(side_effect=effect)

        p, t = settings.profile_url, settings.tools_url
        add("GET", p, r"/runs/(?P<run_id>[^/?]+)/steps/(?P<name>[^/?]+)", self._get_step)
        add("PUT", p, r"/runs/(?P<run_id>[^/?]+)/steps/(?P<name>[^/?]+)", self._put_step)
        add("POST", p, r"/runs", self._create_run)
        add("GET", p, r"/runs/(?P<run_id>[^/?]+)", self._get_run)
        add("PATCH", p, r"/runs/(?P<run_id>[^/?]+)", self._patch_run)
        add("GET", p, r"/profiles/(?P<user_id>[^/?]+)", self._get_profile)
        add("POST", p, r"/ideas/(?P<idea_id>[^/?]+)/versions", self._add_version)
        add("GET", p, r"/ideas/(?P<idea_id>[^/?]+)", self._get_idea)
        add("POST", p, r"/ideas", self._create_idea)
        add("POST", p, r"/verdicts", self._store_verdict)
        add("GET", p, r"/verdicts", self._list_verdicts)
        add("POST", p, r"/approvals", lambda request, body: self._append(self.approvals, body))
        add("POST", p, r"/conversations/(?P<idea_id>[^/?]+)/turns",
            lambda request, body, idea_id: self._append(self.turns, {**body, "idea_id": idea_id}))
        add("POST", p, r"/cache/verdict-key", self._verdict_key)
        add("GET", p, r"/cache/(?P<key>[^?]+)", self._cache_get)
        add("PUT", p, r"/cache/(?P<key>[^?]+)", self._cache_put)
        add("GET", t, r"/budget/(?P<run_id>[^/?]+)", lambda request, body, run_id: self._budget(run_id))
        add("PUT", t, r"/budget/(?P<run_id>[^/?]+)/caps", self._set_caps)
        add("POST", t, r"/budget/(?P<run_id>[^/?]+)/extend", self._extend)
        add("POST", t, r"/llm", self._llm)
        add_async("POST", settings.kb_url, r"/search", self._search)
        add("POST", settings.kb_url, r"/ingest/run", self._ingest)
        add("POST", settings.kb_url, r"/cards/lookup", self._lookup)
        add("POST", settings.scouts_url, r"/scout", self._scout)
        add("POST", settings.critic_url, r"/guard/input", self._guard_input)
        add("POST", settings.critic_url, r"/guard/budget",
            lambda request, body: httpx.Response(200, json={"decision": self.guard_budget, "message": ""}))
        add("POST", settings.critic_url, r"/check", self._check)
        add_async("POST", settings.validators_url, r"/score/(?P<scorer>[^/?]+)", self._score)
        add("POST", settings.verdict_url, r"/verdict", self._verdict)
        add("POST", settings.ideation_url, r"/ideate", self._ideate)
        add("POST", settings.ideation_url, r"/gaps", lambda request, body: httpx.Response(200, json=body))
        add("POST", settings.ideation_url, r"/skeptic", self._skeptic)
        add("POST", settings.analyst_url, r"/niches/match", lambda request, body: httpx.Response(200, json=self.niches))
        add("GET", settings.analyst_url, r"/niches", lambda request, body: httpx.Response(200, json=self.all_niches))
        add("GET", settings.analyst_url, r"/gaps", lambda request, body: httpx.Response(200, json=self.gaps))

    @staticmethod
    def _append(store: list[dict[str, Any]], body: dict[str, Any]) -> httpx.Response:
        store.append(body)
        return httpx.Response(201, json=body)

    # ------------------------------------------------------------------ profile
    def _create_run(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.runs[body["run_id"]] = {**self.runs.get(body["run_id"], {}), **body}
        return httpx.Response(201, json=self.runs[body["run_id"]])

    def _get_run(self, request: httpx.Request, body: Any, run_id: str) -> httpx.Response:
        if run_id not in self.runs:
            return httpx.Response(404, json={"detail": "run not found"})
        return httpx.Response(200, json=self.runs[run_id])

    def _patch_run(self, request: httpx.Request, body: dict[str, Any], run_id: str) -> httpx.Response:
        if run_id not in self.runs:
            return httpx.Response(404, json={"detail": "run not found"})
        self.runs[run_id].update(body)
        return httpx.Response(200, json=self.runs[run_id])

    def _get_step(self, request: httpx.Request, body: Any, run_id: str, name: str) -> httpx.Response:
        stored = self.steps.get((run_id, unquote(name)))
        if stored is None:
            return httpx.Response(404, json={"detail": "step not found"})
        return httpx.Response(200, json={"run_id": run_id, "name": unquote(name), **stored})

    def _put_step(self, request: httpx.Request, body: dict[str, Any], run_id: str, name: str) -> httpx.Response:
        if run_id not in self.runs:
            return httpx.Response(404, json={"detail": "run not found"})
        assert len(unquote(name)) <= 80, name  # the profile service's limit on step names
        self.steps[(run_id, unquote(name))] = {"input_hash": body["input_hash"], "output": body["output"]}
        return httpx.Response(200, json={"run_id": run_id, "name": unquote(name), **body})

    def _get_profile(self, request: httpx.Request, body: Any, user_id: str) -> httpx.Response:
        if self.profile is None:
            return httpx.Response(404, json={"detail": "profile not found"})
        return httpx.Response(200, json=self.profile)

    def _get_idea(self, request: httpx.Request, body: Any, idea_id: str) -> httpx.Response:
        if idea_id not in self.ideas:
            return httpx.Response(404, json={"detail": "idea not found"})
        return httpx.Response(200, json=self.ideas[idea_id])

    def _create_idea(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        idea_id = f"idea_g{len(self.ideas)}"
        self.ideas[idea_id] = {"id": idea_id, **body, "latest_version": 1}
        return httpx.Response(201, json=self.ideas[idea_id])

    def _add_version(self, request: httpx.Request, body: dict[str, Any], idea_id: str) -> httpx.Response:
        idea = self.ideas[idea_id]
        idea["latest_version"] += 1
        idea["text"] = body["text"]
        return httpx.Response(201, json={"idea_id": idea_id, "version": idea["latest_version"], **body})

    def _store_verdict(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.verdicts.append(body)
        return httpx.Response(201, json={"id": len(self.verdicts), "idea_id": body["idea_id"], "version": body["version"]})

    def _list_verdicts(self, request: httpx.Request, body: Any) -> httpx.Response:
        idea_id = request.url.params.get("idea_id")
        return httpx.Response(200, json=[v for v in self.verdicts if v["idea_id"] == idea_id])

    def _verdict_key(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        digest = hashlib.sha256(" ".join(body["idea_text"].split()).encode()).hexdigest()[:16]
        return httpx.Response(200, json={"key": f"verdict:{digest}:{body['user_id']}:p{body['profile_version']}:r1:w1:m11@v1"})

    def _cache_get(self, request: httpx.Request, body: Any, key: str) -> httpx.Response:
        key = unquote(key)
        return httpx.Response(200, json={"key": key, "hit": key in self.cache, "value": self.cache.get(key)})

    def _cache_put(self, request: httpx.Request, body: Any, key: str) -> httpx.Response:
        self.cache[unquote(key)] = body
        return httpx.Response(200, json={"key": unquote(key), "ttl": 86400})

    # ------------------------------------------------------------------ tool layer
    def _budget(self, run_id: str) -> httpx.Response:
        exceeded = [name for name, cap in self.caps.items() if self.spent[name] >= cap]
        return httpx.Response(200, json={"run_id": run_id, **self.spent, "caps": self.caps, "exceeded": exceeded})

    def _set_caps(self, request: httpx.Request, body: dict[str, Any], run_id: str) -> httpx.Response:
        self.caps = {name: value for name, value in body.items() if value > 0}
        return self._budget(run_id)

    def _extend(self, request: httpx.Request, body: dict[str, Any], run_id: str) -> httpx.Response:
        self.extensions.append(body)
        for name, amount in body.items():
            if name in self.caps:
                self.caps[name] += amount
        return self._budget(run_id)

    def _llm(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.llm_requests.append(body)
        if self.llm_fails:
            return httpx.Response(500, json={"detail": "model unavailable"})
        user = body["messages"][1]["content"]
        if body["schema_name"] == "QuestionsOut":
            ids = [need for need in ("target_user", "scope", "hours") if f'"id": "{need}"' in user]
            data: dict[str, Any] = {"questions": [{"id": need, "text": f"Worded question about {need}?"} for need in ids]}
        else:
            data = {"text": self.rewrite_text, "summary": "narrowed the segment"}
        return httpx.Response(200, json={"content": "", "data": data, "model": "fake-model", "cost_usd": 0.0002})

    # ------------------------------------------------------------------ kb, scouts, critic
    async def _search(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.searches_in_flight += 1
        self.max_searches_in_flight = max(self.max_searches_in_flight, self.searches_in_flight)
        await asyncio.sleep(0.005)
        self.searches_in_flight -= 1
        items = self.evidence_after_scout if self.ingested else self.evidence
        return httpx.Response(200, json={"items": items, "n_cards": len(items), "n_platforms": 2})

    def _ingest(self, request: httpx.Request, body: Any) -> httpx.Response:
        self.ingested = self.scouted
        return httpx.Response(200, json={"run_id": "ing_1", "added": 5})

    def _lookup(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        found = {eid: evidence_item(eid.split("#")[0]) for eid in body["ids"] if eid.startswith("card_")}
        return httpx.Response(200, json={"found": found, "missing": [eid for eid in body["ids"] if eid not in found]})

    def _scout(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.scouted = True
        return httpx.Response(200, json={"items": 5, "by_source": {"hn": 5}, "errors": {}})

    def _guard_input(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        if not self.input_allowed:
            return httpx.Response(200, json={"allowed": False, "flags": ["injection"], "reason": "prompt injection"})
        cleaned = body["text"].replace(self.input_strips, "").strip() if self.input_strips else body["text"]
        flags = ["injection:stripped"] if cleaned != body["text"] else []
        return httpx.Response(200, json={"allowed": True, "flags": flags, "cleaned_text": cleaned})

    def _check(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        results = [
            {"id": claim["id"], "supported": claim["text"] in self.supported,
             "reason": "evidence agrees" if claim["text"] in self.supported else "evidence does not say this"}
            for claim in body["claims"]
        ]
        return httpx.Response(200, json={"results": results})

    # ------------------------------------------------------------------ validators and verdict
    def scorer_result(self, scorer: str) -> dict[str, Any]:
        cards = {"demand_pain": ["card_1", "card_2"], "competition_differentiation": ["card_3"],
                 "feasibility_learning": ["card_4"], "risk": ["card_5"]}[scorer]
        ids = [f"{card}#c0" for card in cards]
        dims = {"demand_pain": ["demand_pain"], "competition_differentiation": ["competition", "differentiation"],
                "feasibility_learning": ["feasibility", "learning"], "risk": ["risk"]}[scorer]
        return {
            "scorer": scorer,
            "scores": [score(dim, self.scores[dim], ids) for dim in dims],
            "facts": self.facts,
            "evidence": [evidence_item(card) for card in cards],
        }

    async def _score(self, request: httpx.Request, body: dict[str, Any], scorer: str) -> httpx.Response:
        self.scorer_calls[scorer] += 1
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0.01)
            mode = self.scorer_mode.get(scorer, "ok")
            if mode == "timeout":
                raise httpx.ReadTimeout("the scorer did not answer in time", request=request)
            if mode == "error":
                return httpx.Response(503, json={"detail": "scorer unavailable"})
            if mode == "invalid":
                return httpx.Response(200, json={"scorer": scorer, "scores": [{"dimension": "vibes", "score": 11}]})
            if mode == "budget":
                return httpx.Response(409, json={"detail": "budget_exceeded", "exceeded": ["cost_usd"]})
            return httpx.Response(200, json=self.scorer_result(scorer))
        finally:
            self.in_flight -= 1

    def _verdict(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        if self.verdict_fails or self.verdict_failures_left > 0:
            self.verdict_failures_left -= 1
            return httpx.Response(500, json={"detail": "engine crashed"})
        verdict = decide(VerdictRequest.model_validate(body), RULES, rubrics_version="r1")
        return httpx.Response(200, json=verdict.model_dump(mode="json"))

    # ------------------------------------------------------------------ ideation
    def _ideate(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        self.ideate_requests.append(body)
        index = body["round"] - 1
        ideas = self.ideate_rounds[index] if index < len(self.ideate_rounds) else []
        return httpx.Response(200, json={"run_id": body["run_id"], "ideas": ideas})

    def _skeptic(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        if body.get("idea"):  # challenge mode: one validated idea
            objections = self.objections_by_title.get(body["idea"]["title"], self.objections)
            return httpx.Response(200, json={"objections": objections})
        objections = [o for idea in body["ideas"] for o in self.debate_objections.get(idea["ref"], [])]
        return httpx.Response(200, json={"objections": objections})


@pytest.fixture
def budgets() -> Budgets:
    """The repository's budgets, with one retry and no back-off so failure cases stay fast."""
    return load_budgets().with_limits(agent_retries=1, retry_backoff_s=0.0, agent_timeout_s=5.0)


@pytest.fixture
def world(budgets: Budgets, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    monkeypatch.delenv("LLM_REPLAY_DIR", raising=False)
    monkeypatch.delenv("LLM_RECORD_DIR", raising=False)
    with respx.mock(assert_all_called=False) as router:
        fake = World(budgets)
        fake.router = router
        fake.install(router)
        yield fake
