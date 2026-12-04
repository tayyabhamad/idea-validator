"""Trace intake and read-back: files on disk, the run list, restarts and failures."""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from iv_agentops import main
from iv_agentops.config import OpsConfig
from iv_agentops.index import IndexUnavailable, InMemoryTraceIndex, RunRow
from iv_agentops.service import OpsService
from iv_agentops.store import TraceStore, file_name

from ivcommon.schemas import TraceRecord

Make = Callable[..., TraceRecord]
BASE = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)


def as_json(records: list[TraceRecord]) -> list[dict[str, Any]]:
    return [json.loads(record.model_dump_json()) for record in records]


async def test_health_and_ready(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health")).json() == {"status": "ok", "service": "agentops"}
    assert (await client.get("/ready")).json() == {"ready": True, "service": "agentops"}


async def test_one_record_is_appended_to_its_run_file_and_read_back(
    client: httpx.AsyncClient, ops: OpsService, make_record: Make
) -> None:
    sent = make_record("run_1", 1, "orchestrator", "decision", "run_start", 0, input={"kind": "validate"})

    response = await client.post("/trace", content=sent.model_dump_json(), headers={"content-type": "application/json"})

    assert response.status_code == 202 and response.json() == {"accepted": 1}
    file = ops.store.dir / "run_1.jsonl"
    assert [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] == as_json([sent])
    read = await client.get("/runs/run_1/trace")
    assert read.status_code == 200 and read.json() == as_json([sent])


async def test_a_list_is_split_by_run_appended_and_read_back_in_step_order(
    client: httpx.AsyncClient, ops: OpsService, fixture_trace: list[TraceRecord]
) -> None:
    shuffled = list(fixture_trace)
    random.Random(7).shuffle(shuffled)

    first = await client.post("/trace", json=as_json(shuffled[:25]))
    second = await client.post("/trace", json=as_json(shuffled[25:]))

    assert (first.status_code, second.status_code) == (202, 202)
    assert first.json()["accepted"] + second.json()["accepted"] == len(fixture_trace) == 40
    assert sorted(path.name for path in ops.store.dir.glob("*.jsonl")) == [
        "ingest-1.jsonl", "run_1.jsonl", "run_2.jsonl", "run_3.jsonl", "run_4.jsonl",
    ]
    for run_id in ("run_1", "run_2", "run_3", "run_4", "ingest-1"):
        expected = [record for record in fixture_trace if record.run_id == run_id]
        assert (await client.get(f"/runs/{run_id}/trace")).json() == as_json(expected)
    # appended, never rewritten: the file holds the records in the order they arrived
    arrived = [record.step_id for record in shuffled if record.run_id == "run_1"]
    lines = (ops.store.dir / "run_1.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["step_id"] for line in lines] == arrived


async def test_a_record_without_a_time_gets_the_time_it_arrived(
    client: httpx.AsyncClient, make_record: Make
) -> None:
    sent = make_record("run_9", 1, "kb", "tool_call", "search_kb", None)

    await client.post("/trace", json=as_json([sent]))

    stored = (await client.get("/runs/run_9/trace")).json()
    assert datetime.fromisoformat(stored[0]["ts"]) == BASE + timedelta(minutes=10)  # the service's clock


async def test_unknown_runs_and_invalid_records_are_refused(client: httpx.AsyncClient, ops: OpsService) -> None:
    assert (await client.get("/runs/nope/trace")).status_code == 404
    assert (await client.post("/trace", json={"run_id": "r", "agent": "kb"})).status_code == 422
    assert (await client.post("/trace", json=[{"run_id": "r", "step_id": 1, "agent": "kb", "kind": "guess"}])).status_code == 422
    assert not ops.store.dir.exists()  # nothing was written for a refused request


async def test_a_run_id_cannot_leave_the_trace_folder(ops: OpsService, make_record: Make) -> None:
    await ops.ingest([make_record("../../etc/passwd", 1, "kb", "tool_call", "search_kb")])

    files = list(ops.store.dir.rglob("*"))
    assert [path.name for path in files] == [".._.._etc_passwd.jsonl"] and files[0].parent == ops.store.dir
    assert file_name("") == "_.jsonl" and file_name("a b/c") == "a_b_c.jsonl"
    read = ops.trace("../../etc/passwd")
    assert read is not None and read[0].run_id == "../../etc/passwd"
    assert ops.trace(".._.._etc_passwd") is None  # another id with the same file name does not see the records


async def test_runs_lists_the_newest_first_with_cost_latency_status_and_steps(
    client: httpx.AsyncClient, fixture_trace: list[TraceRecord]
) -> None:
    await client.post("/trace", json=as_json(fixture_trace))

    rows = (await client.get("/runs")).json()

    assert [row["run_id"] for row in rows] == ["ingest-1", "run_4", "run_3", "run_2", "run_1"]
    by_id = {row["run_id"]: row for row in rows}
    assert by_id["run_1"] == {
        "run_id": "run_1", "cost": 0.004, "latency": 10000, "status": "done", "steps": 20,
        "started_at": "2026-12-04T06:00:00Z", "updated_at": "2026-12-04T06:01:10Z",
    }
    assert (by_id["run_2"]["cost"], by_id["run_2"]["latency"], by_id["run_2"]["status"]) == (0.002, 4000, "done")
    assert (by_id["run_3"]["status"], by_id["run_4"]["latency"], by_id["ingest-1"]["status"]) == ("failed", 20000, "error")
    assert [row["run_id"] for row in (await client.get("/runs", params={"limit": 2})).json()] == ["ingest-1", "run_4"]
    assert (await client.get("/runs", params={"limit": 0})).status_code == 422


async def test_a_restart_rebuilds_the_numbers_and_the_index_from_the_files(
    ops: OpsService, fixture_trace: list[TraceRecord]
) -> None:
    await ops.ingest(fixture_trace)
    before = ops.summary()

    restarted = OpsService(trace_dir=ops.store.dir, index=InMemoryTraceIndex(), config=OpsConfig(), clock=ops.clock)

    assert restarted.summary() == before
    assert [row.run_id for row in await restarted.runs(3)] == ["ingest-1", "run_4", "run_3"]
    assert restarted.trace("run_2") == ops.trace("run_2")


async def test_startup_rebuilds_from_the_files_before_the_first_request(
    ops: OpsService, fixture_trace: list[TraceRecord]
) -> None:
    ops.store.append(fixture_trace)  # files left by an earlier process

    async with main.lifespan(main.app):
        assert len(ops.ledger.runs) == 5
        assert isinstance(ops.index, InMemoryTraceIndex) and sorted(ops.index.rows) == [
            "ingest-1", "run_1", "run_2", "run_3", "run_4",
        ]


async def test_a_damaged_line_does_not_hide_the_rest_of_the_file(ops: OpsService, make_record: Make) -> None:
    await ops.ingest([make_record("run_1", 1, "kb", "tool_call", "search_kb")])
    with (ops.store.dir / "run_1.jsonl").open("a", encoding="utf-8") as file:
        file.write('{"run_id": "run_1", "step_id": 2, "agent": "kb", "ki\n\n')
    await ops.ingest([make_record("run_1", 3, "kb", "tool_call", "search_kb")])

    read = ops.trace("run_1")

    assert read is not None and [record.step_id for record in read] == [1, 3]
    assert [record.step_id for record in TraceStore(ops.store.dir).everything()] == [1, 3]


class BrokenIndex:
    """An index whose database is down."""

    def __init__(self) -> None:
        self.attempts = 0

    async def upsert(self, rows: list[RunRow]) -> None:
        self.attempts += 1
        raise IndexUnavailable("connection refused")

    async def recent(self, limit: int) -> list[RunRow]:
        raise IndexUnavailable("connection refused")

    async def save_drift(self, report: dict[str, Any]) -> None:
        raise IndexUnavailable("connection refused")

    async def latest_drift(self) -> dict[str, Any] | None:
        raise IndexUnavailable("connection refused")

    async def ping(self) -> bool:
        return False


async def test_a_failing_index_never_fails_intake(
    client: httpx.AsyncClient, ops: OpsService, fixture_trace: list[TraceRecord]
) -> None:
    ops.index = broken = BrokenIndex()

    response = await client.post("/trace", json=as_json(fixture_trace))

    assert response.status_code == 202
    assert len((await client.get("/runs/run_1/trace")).json()) == 20
    rows = (await client.get("/runs")).json()  # answered from memory instead
    assert [row["run_id"] for row in rows][:2] == ["ingest-1", "run_4"] and broken.attempts >= 1
    assert (await client.get("/ready")).status_code == 200

    ops.index = InMemoryTraceIndex()  # the database is back: the rows it missed are written on the next read
    assert [row.run_id for row in await ops.runs(10)] == ["ingest-1", "run_4", "run_3", "run_2", "run_1"]


async def test_a_trace_folder_that_cannot_be_written_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_record: Make
) -> None:
    blocker = tmp_path / "traces"
    blocker.write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(main, "_service", OpsService(trace_dir=blocker, index=InMemoryTraceIndex(), config=OpsConfig()))
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agentops.test") as http:
        sent = make_record("run_1", 1, "kb", "tool_call", "search_kb")
        response = await http.post("/trace", json=as_json([sent]))

        assert response.status_code == 503 and "trace not stored" in response.json()["detail"]
        assert (await http.get("/ready")).status_code == 503
        assert (await http.get("/summary")).json()["runs"]["total"] == 0  # a record that was not stored is not counted
