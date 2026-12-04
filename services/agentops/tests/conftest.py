"""Fixtures for the AgenticOps tests: a service on a temporary trace folder and a fixture trace.

The fixture trace is five runs written the way the services write their records. Every number the
summary tests assert can be worked out from the table in `fixture_trace` by hand.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from iv_agentops import main
from iv_agentops.config import OpsConfig
from iv_agentops.index import InMemoryTraceIndex
from iv_agentops.service import OpsService

from ivcommon import clients
from ivcommon.schemas import TraceRecord

BASE = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)
NOW = BASE + timedelta(minutes=10)
ORCH = "orchestrator"


def record(run_id: str, step: int, agent: str, kind: str, tool: str, at: float | None = 0, **fields: Any) -> TraceRecord:
    ts = BASE + timedelta(seconds=at) if at is not None else None
    return TraceRecord(run_id=run_id, step_id=step, agent=agent, kind=kind, tool=tool, ts=ts, **fields)  # type: ignore[arg-type]


def svc(body: dict[str, Any]) -> dict[str, Any]:
    """The output the orchestrator records for a service call that answered 200."""
    return {"status": 200, "body": body}


def _fixture_trace() -> list[TraceRecord]:
    r = record
    verdict = lambda label: {"idea_id": "idea", "title": "T", "verdict": label, "stability": "STABLE"}  # noqa: E731
    return [
        # run_1: validate, waits 60 s for a deep-search approval (approved), ends GO. Cost 0.004, working time 10 s.
        r("run_1", 1, ORCH, "decision", "run_start", 0, input={"run_id": "run_1", "kind": "validate", "user_id": "u"}),
        r("run_1", 2, ORCH, "decision", "run_status", 0, output={"status": "running", "state": "INTAKE"}),
        r("run_1", 3, "critic", "decision", "guard.input", 1, latency_ms=4, output={"allowed": True, "flags": []}),
        r("run_1", 4, ORCH, "tool_call", "svc:critic:POST:/guard/input", 1, latency_ms=10, output=svc({"allowed": True})),
        r("run_1", 5, ORCH, "tool_call", "svc:profile:GET:/cache/verdict%3Aabc", 1, latency_ms=6, output=svc({"hit": False})),
        r("run_1", 6, "kb", "tool_call", "search_kb", 2, latency_ms=120),
        r("run_1", 7, "kb", "tool_call", "search_kb", 2, latency_ms=6, cache_hit=True),
        r("run_1", 8, ORCH, "decision", "approval_request", 3, input={"action": "deep_search"}),
        r("run_1", 9, ORCH, "decision", "run_status", 3, output={"status": "waiting_approval", "state": "WAITING_APPROVAL"}),
        r("run_1", 10, ORCH, "decision", "approval", 63, output={"approved": True, "action": "deep_search"}),
        r("run_1", 11, "scout.hn", "tool_call", "fetch", 64, latency_ms=200, output={"status": 200, "blocked": False}),
        r("run_1", 12, "scout.hn", "decision", "sanitiser", 64, latency_ms=1,
          output={"action": "stripped", "removed": {"ignore_instructions": 2, "hidden_text": 1}}),
        r("run_1", 13, "demand_pain", "llm_call", "openrouter", 66, latency_ms=800, tokens_in=900, tokens_out=120,
          cost_usd=0.003, model="m"),
        r("run_1", 14, "competition", "llm_call", "openrouter", 66, tokens_in=800, tokens_out=100, cache_hit=True),
        r("run_1", 15, "scorer", "decision", "score", 67, latency_ms=300, input={"dimension": "feasibility"},
          output={"score": 4, "fallback": False, "abstained": False}),
        r("run_1", 16, "scorer", "llm_call", "model-server", 67, latency_ms=250),
        r("run_1", 17, "scorer", "decision", "score", 68, latency_ms=900, cost_usd=0.001, input={"dimension": "risk"},
          output={"score": 2, "fallback": True, "abstained": False}),
        r("run_1", 18, "scorer", "decision", "score", 68, latency_ms=2, input={"dimension": "learning"},
          output={"abstained": True, "why": "no_evidence"}),
        r("run_1", 19, ORCH, "decision", "result", 70, output={"kind": "validate", "verdicts": [verdict("GO")]}),
        r("run_1", 20, ORCH, "decision", "run_status", 70, output={"status": "done", "state": "DONE"}),
        # run_2: validate, the approval is declined after 30 s, ends NO-GO. Cost 0.002, working time 4 s.
        r("run_2", 1, ORCH, "decision", "run_start", 100, input={"run_id": "run_2", "kind": "validate", "user_id": "u"}),
        r("run_2", 2, ORCH, "tool_call", "svc:profile:GET:/cache/verdict%3Adef", 100, latency_ms=5, output=svc({"hit": False})),
        r("run_2", 3, ORCH, "decision", "approval_request", 101, input={"action": "deep_search"}),
        r("run_2", 4, ORCH, "decision", "run_status", 101, output={"status": "waiting_approval"}),
        r("run_2", 5, ORCH, "decision", "approval", 131, output={"approved": False, "action": "deep_search"}),
        r("run_2", 6, "risk", "llm_call", "openrouter", 133, latency_ms=600, tokens_in=500, tokens_out=50, cost_usd=0.002),
        r("run_2", 7, ORCH, "decision", "result", 134, output={"kind": "validate", "verdicts": [verdict("NO-GO")]}),
        r("run_2", 8, ORCH, "decision", "run_status", 134, output={"status": "done"}),
        # run_3: the input rail refuses the idea, the run fails. The refusal is recorded twice and counted once.
        r("run_3", 1, ORCH, "decision", "run_start", 200, input={"run_id": "run_3", "kind": "validate", "user_id": "u"}),
        r("run_3", 2, "critic", "decision", "guard.input", 200, latency_ms=3,
          output={"allowed": False, "flags": ["instruction_override"]}),
        r("run_3", 3, ORCH, "tool_call", "svc:critic:POST:/guard/input", 200, latency_ms=9, output=svc({"allowed": False})),
        r("run_3", 4, ORCH, "decision", "run_status", 201, output={"status": "failed", "error": "input refused"}),
        # run_4: discover, two verdicts (one from the verdict cache). Cost 0.012, working time 20 s.
        r("run_4", 1, ORCH, "decision", "run_start", 300, input={"run_id": "run_4", "kind": "discover", "user_id": "u"}),
        r("run_4", 2, "ideator", "llm_call", "openrouter", 310, latency_ms=4000, tokens_in=2000, tokens_out=600,
          cost_usd=0.012),
        r("run_4", 3, ORCH, "tool_call", "svc:profile:GET:/cache/verdict%3Aghi", 311, latency_ms=4, output=svc({"hit": True})),
        r("run_4", 4, ORCH, "tool_call", "svc:critic:POST:/guard/input", 311, output=svc({"allowed": False})),
        r("run_4", 5, ORCH, "decision", "result", 320,
          output={"kind": "discover", "verdicts": [verdict("GO"), verdict("PIVOT")]}),
        r("run_4", 6, ORCH, "decision", "run_status", 320, output={"status": "done"}),
        # ingest-1: a run the orchestrator does not drive; its last step failed.
        r("ingest-1", 1, "scout.github", "tool_call", "fetch", 400, latency_ms=3, cache_hit=True),
        r("ingest-1", 2, "scout.github", "tool_call", "fetch", 401, latency_ms=150, error="http_500"),
    ]


@pytest.fixture
def make_record() -> Callable[..., TraceRecord]:
    return record


@pytest.fixture
def fixture_trace() -> list[TraceRecord]:
    return _fixture_trace()


@pytest.fixture
def verdict_run() -> Callable[..., list[TraceRecord]]:
    """Records of a short run that ends with one verdict, for tests that need many verdicts."""

    def build(run_id: str, label: str, at: float = 0) -> list[TraceRecord]:
        return [
            record(run_id, 1, ORCH, "decision", "run_start", at, input={"run_id": run_id, "kind": "validate"}),
            record(run_id, 2, ORCH, "decision", "result", at + 1, output={"verdicts": [{"verdict": label}]}),
            record(run_id, 3, ORCH, "decision", "run_status", at + 1, output={"status": "done"}),
        ]

    return build


@pytest.fixture
def ops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> OpsService:
    """A service on an empty trace folder, with the in-memory index and a fixed clock."""
    service = OpsService(
        trace_dir=tmp_path / "data" / "traces", index=InMemoryTraceIndex(), config=OpsConfig(), clock=lambda: NOW
    )
    monkeypatch.setattr(main, "_service", service)
    monkeypatch.setattr(clients, "_shared", None)  # the shared client must not outlive a test's event loop
    return service


@pytest.fixture
async def client(ops: OpsService) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agentops.test") as http:
        yield http


@pytest.fixture
def upstream() -> Iterator[respx.MockRouter]:
    """The knowledge base and the analyst, mocked. Any other outgoing call fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router
