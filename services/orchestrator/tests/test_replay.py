"""The replay command: a recorded trace reproduces the verdict with no service call."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from iv_agentops.config import OpsConfig
from iv_agentops.index import InMemoryTraceIndex
from iv_agentops.service import OpsService
from iv_orchestrator import replay as replay_module
from iv_orchestrator.replay import ReplayTransport, replay

from ivcommon.clients import ServiceError
from ivcommon.schemas import TraceRecord
from ivcommon.settings import settings

World = Any  # the `world` fixture from conftest.py


def silence(world: World) -> None:
    """Take every fake service away: from here on, any call to a service would fail the test."""
    world.router.clear()
    world.router.route().mock(side_effect=AssertionError("a replay must not call any service"))
    world.calls.clear()


async def test_replay_reproduces_the_verdict_from_the_recorded_trace(world: World) -> None:
    world.objections = [
        {"ref": "idea_1", "dimension": "competition", "claim": "Three free apps already do this", "evidence_ids": ["card_7#c0"]},
    ]
    world.supported = {"Three free apps already do this"}
    status = await world.validate()
    records = list(world.tracer.records)
    silence(world)

    report = await replay(records)

    assert report.matches and report.status == "done" and report.misses == [] and report.diverged == []
    assert report.served > 20 and world.calls == []
    assert report.replayed["verdicts"] == [{
        "idea_id": "idea_1", "title": "Flat expenses", "verdict": "GO", "stability": "STABLE",
        "score": status.result["verdict"]["score"], "confidence": status.result["verdict"]["confidence"],
        "scores": {s["dimension"]: s["score"] for s in status.result["verdict"]["scores"]},
    }]
    assert report.replayed["verdicts"][0]["scores"]["competition"] == 3.0  # the challenge adjustment is replayed too
    assert "MATCH: the replay reproduces the final verdict" in report.text()


async def test_replay_feeds_back_the_recorded_answers_and_approvals(world: World) -> None:
    world.evidence = world.evidence[:2]  # thin evidence: the run asks for a deep search
    world.scorer_mode["risk"] = "timeout"  # and one scorer fails, which must replay as a failure
    await world.validate(title="AI thing", text="Something clever with AI.")  # vague: the run asks questions
    await world.rt.answer("run_1", {"target_user": "Students in shared flats", "scope": "A web app that splits bills"})
    await world.rt.wait("run_1")
    await world.rt.approve("run_1", True)
    status = await world.rt.wait("run_1")
    assert status.status == "done" and status.result["deep_search"] == "ran"
    records = list(world.tracer.records)
    silence(world)

    report = await replay(records)

    assert report.matches and report.misses == [] and report.diverged == [] and report.status == "done"
    assert report.replayed["verdicts"][0]["scores"]["risk"] is None  # the recorded timeout abstains again
    assert report.replayed["verdicts"][0]["verdict"] == status.result["verdict"]["verdict"]


async def test_replay_of_a_discover_run_reproduces_every_ranked_verdict(world: World) -> None:
    world.ideate_rounds = [[
        {"ref": f"i{n}", "title": f"Idea {n}", "pitch": f"Idea {n}: a tool for students that tracks one thing."}
        for n in range(1, 5)
    ]]
    status = await world.run("discover", {"wish": "student life"})
    records = list(world.tracer.records)
    silence(world)

    report = await replay(records)

    assert report.matches and report.kind == "discover" and report.misses == [] and report.diverged == []
    assert [v["title"] for v in report.replayed["verdicts"]] == [idea["title"] for idea in status.result["ideas"]]


async def test_replay_notices_a_trace_that_no_longer_gives_the_same_verdict(world: World) -> None:
    await world.validate()
    records = list(world.tracer.records)
    for record in records:  # tamper with one recorded scorer answer
        if record.tool == "svc:validators:POST:/score/feasibility_learning":
            record.output["body"]["scores"][0]["score"] = 0.5
    silence(world)

    report = await replay(records)

    # The changed score reaches the Verdict Engine call, which no longer is the recorded request.
    assert not report.matches
    assert "svc:verdict:POST:/verdict" in report.diverged
    assert "NO MATCH" in report.text() and "requests that differ from the recording" in report.text()


async def test_replay_reports_a_different_verdict(world: World) -> None:
    await world.validate()
    records = list(world.tracer.records)
    for record in records:  # the recorded Verdict Engine answer now says something else
        if record.tool == "svc:verdict:POST:/verdict":
            record.output["body"]["verdict"] = "PIVOT"
    silence(world)

    report = await replay(records)

    assert not report.matches and not report.same_verdict
    assert report.replayed["verdicts"][0]["verdict"] == "PIVOT"
    assert "NO MATCH: the replay ends with a different verdict" in report.text()


async def test_replay_needs_the_start_of_the_run(world: World) -> None:
    await world.validate()
    records = [record for record in world.tracer.records if record.tool != "run_start"]

    with pytest.raises(ValueError, match="no run_start record"):
        await replay(records)


async def test_replay_transport_answers_from_recordings_only() -> None:
    def record(step: int, tool: str, body: Any, output: dict[str, Any]) -> TraceRecord:
        from iv_orchestrator.services import request_key

        return TraceRecord(run_id="r", step_id=step, agent="orchestrator", kind="tool_call", tool=tool,
                           input={"key": request_key(body, None)}, output=output)

    transport = ReplayTransport([
        record(1, "svc:kb:POST:/search", {"query": "a", "parent_step": 3}, {"status": 200, "body": {"items": [1]}}),
        record(2, "svc:kb:POST:/search", {"query": "b"}, {"status": 200, "body": {"items": [2]}}),
        record(3, "svc:verdict:POST:/verdict", {"x": 1}, {"status": 503, "detail": "down"}),
    ])

    async def send(service: str, path: str, body: Any) -> Any:
        return await transport.send(service, "POST", path, body=body, params=None, timeout=1.0)

    # matched by request, not by order, and the step numbering of the replay does not matter
    assert await send("kb", "/search", {"query": "b"}) == {"items": [2]}
    assert await send("kb", "/search", {"query": "a", "parent_step": 99}) == {"items": [1]}
    with pytest.raises(ServiceError, match="503: down"):
        await send("verdict", "/verdict", {"x": 1})
    with pytest.raises(ServiceError, match="no recorded response"):
        await send("scouts", "/scout", {})
    assert transport.served == 3 and transport.misses == ["svc:scouts:POST:/scout"] and transport.diverged == []
    # a request the recording does not hold is answered from the same endpoint, and reported
    other = ReplayTransport([record(1, "svc:kb:POST:/search", {"query": "a"}, {"status": 200, "body": {"items": [1]}})])
    assert await other.send("kb", "POST", "/search", body={"query": "z"}, params=None, timeout=1.0) == {"items": [1]}
    assert other.diverged == ["svc:kb:POST:/search"]


async def test_replay_command_fetches_the_trace_from_agentops_and_prints_the_outcome(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    await world.validate()
    trace = [json.loads(record.model_dump_json()) for record in world.tracer.records]
    world.router.clear()
    route = world.router.get(f"{settings.agentops_url}/runs/run_1/trace").mock(
        return_value=httpx.Response(200, json=trace)
    )

    code = await replay_module.run("run_1")

    out = capsys.readouterr().out
    assert code == 0 and route.called
    assert "run run_1 (validate)" in out and "recorded: GO STABLE score=77.5" in out
    assert "replayed: GO STABLE score=77.5" in out and out.strip().endswith("MATCH: the replay reproduces the final verdict")


async def test_replay_command_reads_a_trace_file_and_reports_a_missing_run(
    world: World, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    await world.validate()
    file = tmp_path / "run_1.jsonl"
    file.write_text("\n".join(record.model_dump_json() for record in world.tracer.records), encoding="utf-8")
    world.router.clear()
    world.router.get(f"{settings.agentops_url}/runs/nope/trace").mock(
        return_value=httpx.Response(404, json={"detail": "no"})
    )

    assert await replay_module.run("run_1", str(file)) == 0
    assert await replay_module.run("nope") == 2
    assert "replay of nope failed" in capsys.readouterr().err


async def test_a_trace_stored_by_agentops_replays_and_gives_the_run_its_numbers(world: World, tmp_path: Any) -> None:
    """The two services agree on the record shapes: what the orchestrator writes, AgenticOps stores and reads."""
    world.evidence = world.evidence[:2]  # thin evidence: the run asks to approve a deep search
    await world.validate()
    await world.rt.approve("run_1", True)
    status = await world.rt.wait("run_1")
    ops = OpsService(trace_dir=tmp_path / "traces", index=InMemoryTraceIndex(), config=OpsConfig())
    await ops.ingest(list(world.tracer.records))
    stored = ops.trace("run_1")
    silence(world)

    report = await replay(stored or [])

    assert stored is not None and len(stored) == len(world.tracer.records)
    assert report.matches and report.status == "done"
    summary = ops.summary()
    assert summary["runs"] == {"total": 1, "by_status": {"done": 1}, "by_kind": {"validate": 1}}
    assert summary["verdicts"] == {status.result["verdict"]["verdict"]: 1}
    assert summary["approvals"]["requested"] == 1
    assert summary["approvals"]["by_action"] == {"deep_search": {"approved": 1, "declined": 0}}
    assert summary["cache"]["by_layer"]["verdict"] == {"hits": 0, "lookups": 1, "rate": 0.0}
    assert summary["blocked_injections"]["total"] == 0 and summary["errors"] == 0
    row = (await ops.runs(5))[0]
    assert (row.run_id, row.status, row.steps) == ("run_1", "done", len(stored))
