"""Summary numbers from the fixture trace. Each expected value follows from the table in conftest.py."""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

import httpx
from iv_agentops.ledger import Ledger
from iv_agentops.service import OpsService
from iv_agentops.summary import percentile, summarise

from ivcommon.schemas import TraceRecord

Make = Callable[..., TraceRecord]


async def summary_of(ops: OpsService, records: list[TraceRecord]) -> dict[str, Any]:
    await ops.ingest(records)
    return ops.summary()


async def test_runs_by_status_and_kind(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    summary = await summary_of(ops, fixture_trace)

    assert summary["runs"] == {
        "total": 5,
        "by_status": {"done": 3, "error": 1, "failed": 1},
        "by_kind": {"discover": 1, "other": 1, "validate": 3},
    }
    assert (summary["steps"], summary["errors"]) == (40, 1)
    assert summary["tokens"] == {"in": 4200, "out": 870}
    assert summary["generated_at"] == "2026-12-04T06:10:00+00:00"


async def test_cost_per_verdict(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    summary = await summary_of(ops, fixture_trace)

    # 0.004 (run_1, GO) + 0.002 (run_2, NO-GO) + 0.012 (run_4, GO and PIVOT share it) over 4 verdicts
    assert summary["verdicts"] == {"GO": 2, "PIVOT": 1, "NO-GO": 1}
    assert summary["cost_per_verdict_usd"] == 0.0045
    assert summary["cost"] == {
        "total_usd": 0.018, "verdict_runs_usd": 0.018, "verdicts": 4, "per_verdict_usd": 0.0045,
        "by_verdict": {
            "GO": {"count": 2, "cost_usd": 0.01, "avg_cost_usd": 0.005},
            "PIVOT": {"count": 1, "cost_usd": 0.006, "avg_cost_usd": 0.006},
            "NO-GO": {"count": 1, "cost_usd": 0.002, "avg_cost_usd": 0.002},
        },
    }


async def test_latency_per_agent(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    latency = (await summary_of(ops, fixture_trace))["latency"]

    assert latency["per_agent"]["scorer"] == {"steps": 4, "avg_ms": 363.0, "p95_ms": 900.0, "max_ms": 900.0, "errors": 0}
    assert latency["per_agent"]["kb"] == {"steps": 2, "avg_ms": 63.0, "p95_ms": 120.0, "max_ms": 120.0, "errors": 0}
    assert latency["per_agent"]["scout.github"] == {"steps": 2, "avg_ms": 76.5, "p95_ms": 150.0, "max_ms": 150.0, "errors": 1}
    assert latency["per_agent"]["orchestrator"]["steps"] == 9 + 7 + 3 + 5
    assert list(latency["per_agent"]) == sorted(latency["per_agent"])
    # working time of the runs that gave a verdict: 10 s, 4 s and 20 s. The waits for approval are left out.
    assert (latency["verdict_run_avg_ms"], latency["verdict_run_p95_ms"]) == (11333.3, 20000.0)


async def test_cache_hit_rate(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    summary = await summary_of(ops, fixture_trace)

    assert summary["cache"] == {
        "hits": 4, "lookups": 12, "rate": 0.3333,
        "by_layer": {
            "llm": {"hits": 1, "lookups": 4, "rate": 0.25},  # the scorer's own model server has no cache: not a lookup
            "fetch": {"hits": 1, "lookups": 3, "rate": 0.3333},
            "kb_search": {"hits": 1, "lookups": 2, "rate": 0.5},
            "verdict": {"hits": 1, "lookups": 3, "rate": 0.3333},
        },
    }
    assert summary["cache_hit_rate"] == 0.3333


async def test_scorer_fallbacks_approvals_and_blocked_injections(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    summary = await summary_of(ops, fixture_trace)

    assert summary["fallbacks"] == {  # the score that abstained for lack of evidence asked no model
        "scorer": 1, "scored": 2, "rate": 0.5,
        "by_dimension": {"feasibility": {"scored": 1, "fallbacks": 0}, "risk": {"scored": 1, "fallbacks": 1}},
    }
    assert summary["approvals"] == {
        "requested": 2, "approved": 1, "declined": 1, "pending": 0,
        "by_decision": {"approved": 1, "declined": 1},
        "by_action": {"deep_search": {"approved": 1, "declined": 1}},
    }
    # run_3's refusal is in the critic's record and the orchestrator's: one block. run_4 has only the caller's.
    assert summary["blocked_injections"] == {
        "total": 5, "input_guard": 2, "sanitiser": 3, "by_rule": {"hidden_text": 1, "ignore_instructions": 2},
    }


async def test_recent_runs_are_listed_newest_first(ops: OpsService, fixture_trace: list[TraceRecord]) -> None:
    recent = (await summary_of(ops, fixture_trace))["recent_runs"]

    assert [(run["run_id"], run["kind"], run["status"], run["verdicts"]) for run in recent] == [
        ("ingest-1", "other", "error", []),
        ("run_4", "discover", "done", ["GO", "PIVOT"]),
        ("run_3", "validate", "failed", []),
        ("run_2", "validate", "done", ["NO-GO"]),
        ("run_1", "validate", "done", ["GO"]),
    ]
    assert (recent[4]["cost"], recent[4]["latency"], recent[4]["steps"], recent[0]["errors"]) == (0.004, 10000, 20, 1)


async def test_the_order_records_arrive_in_does_not_change_the_numbers(
    ops: OpsService, fixture_trace: list[TraceRecord]
) -> None:
    in_order = summarise(_ledger(fixture_trace).runs.values(), now=ops.clock())
    shuffled = list(fixture_trace)
    random.Random(3).shuffle(shuffled)

    assert summarise(_ledger(shuffled).runs.values(), now=ops.clock()) == in_order


def _ledger(records: list[TraceRecord]) -> Ledger:
    ledger = Ledger()
    for record in records:  # one at a time, as the services send them
        ledger.add([record])
    return ledger


async def test_summary_over_http_and_before_any_record(client: httpx.AsyncClient, fixture_trace: list[TraceRecord]) -> None:
    empty = (await client.get("/summary")).json()
    assert empty["runs"] == {"total": 0, "by_status": {}, "by_kind": {}}
    assert (empty["cost_per_verdict_usd"], empty["cache_hit_rate"], empty["recent_runs"]) == (0.0, 0.0, [])
    assert empty["latency"] == {"per_agent": {}, "verdict_run_avg_ms": 0.0, "verdict_run_p95_ms": 0.0}

    await client.post("/trace", json=[record.model_dump(mode="json") for record in fixture_trace])
    summary = (await client.get("/summary")).json()

    assert (summary["cost_per_verdict_usd"], summary["cache_hit_rate"], summary["runs"]["total"]) == (0.0045, 0.3333, 5)


async def test_metrics_expose_the_same_figures(client: httpx.AsyncClient, fixture_trace: list[TraceRecord]) -> None:
    await client.post("/trace", json=[record.model_dump(mode="json") for record in fixture_trace])

    text = (await client.get("/metrics")).text

    for line in (
        'iv_ops_cost_per_verdict_usd{verdict="all"} 0.0045',
        'iv_ops_cost_per_verdict_usd{verdict="NO-GO"} 0.002',
        'iv_ops_agent_latency_avg_ms{agent="scorer"} 363.0',
        'iv_ops_agent_latency_p95_ms{agent="kb"} 120.0',
        'iv_ops_cache_hit_rate{layer="all"} 0.3333',
        'iv_ops_cache_hit_rate{layer="kb_search"} 0.5',
        'iv_ops_scorer_fallbacks{dimension="risk"} 1.0',
        'iv_ops_approvals{decision="approved"} 1.0',
        'iv_ops_approvals{decision="declined"} 1.0',
        'iv_ops_blocked_injections{rail="input_guard"} 2.0',
        'iv_ops_blocked_injections{rail="sanitiser"} 3.0',
        'iv_ops_runs{status="done"} 3.0',
        'iv_ops_runs{status="failed"} 1.0',
        'iv_ops_verdicts{verdict="GO"} 2.0',
    ):
        assert line in text, line
    assert 'iv_ops_trace_records_total{agent="scorer",kind="decision"}' in text


async def test_a_second_run_of_the_same_run_id_replaces_its_status_and_verdict(ops: OpsService, make_record: Make) -> None:
    orch = "orchestrator"
    await ops.ingest([
        make_record("run_1", 1, orch, "decision", "result", 1, output={"verdicts": [{"verdict": "PIVOT"}]}),
        make_record("run_1", 2, orch, "decision", "run_status", 1, output={"status": "done"}),
        make_record("run_1", 9, orch, "decision", "run_status", 50, output={"status": "failed"}),
        make_record("run_1", 8, orch, "decision", "result", 49, output={"verdicts": [{"verdict": "GO"}]}),
        make_record("run_1", 3, orch, "decision", "run_status", 2, output={"status": "running"}),  # arrives late
    ])

    summary = ops.summary()

    assert summary["runs"]["by_status"] == {"failed": 1} and summary["verdicts"] == {"GO": 1}


async def test_the_oldest_runs_leave_memory_first_but_keep_their_files(ops: OpsService, make_record: Make) -> None:
    ops.ledger.max_runs = 2
    for number in (1, 2, 3):
        await ops.ingest([make_record(f"run_{number}", 1, "kb", "tool_call", "search_kb", number)])
    await ops.ingest([make_record("run_2", 2, "kb", "tool_call", "search_kb", 10)])
    await ops.ingest([make_record("run_4", 1, "kb", "tool_call", "search_kb", 11)])

    assert sorted(ops.ledger.runs) == ["run_2", "run_4"] and ops.summary()["runs"]["total"] == 2
    assert ops.trace("run_1") is not None and ops.trace("run_3") is not None


def test_percentile_is_nearest_rank() -> None:
    assert percentile([], 0.95) == 0.0 and percentile([7], 0.95) == 7.0
    assert percentile(list(range(1, 101)), 0.95) == 95.0 and percentile([5, 1, 3], 0.5) == 3.0
