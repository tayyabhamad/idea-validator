"""Live progress: Redis Stream `events:<run_id>` as Server-Sent Events, replayable with Last-Event-ID."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import fakeredis
import httpx
import respx
from iv_gateway.events import start_after, stream_events

from ivcommon.schemas import RunEvent

PROFILE = "http://profile:8000"
RUN = {"run_id": "run_1", "kind": "validate", "user_id": "u_sana", "idea_id": "idea_7", "status": "running"}


async def emit(redis: fakeredis.FakeAsyncRedis, kind: str, message: str = "", run_id: str = "run_1", **data: Any) -> str:
    """What `ivcommon.trace.Tracer.event` does: one stream entry with a `data` field holding a RunEvent."""
    event = RunEvent(type=kind, message=message, data=data)  # type: ignore[arg-type]
    return str(await redis.xadd(f"events:{run_id}", {"data": event.model_dump_json()}))


def parse(body: str) -> list[dict[str, Any]]:
    """Split an SSE body into events: `{"id": ..., "event": RunEvent dict}`. Comment-only blocks are skipped."""
    events = []
    for block in body.split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        fields = dict(line.split(": ", 1) for line in lines)
        events.append({"id": fields.get("id"), "event": json.loads(fields["data"])})
    return events


async def test_a_late_joiner_gets_every_earlier_event_in_order(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    ids = [
        await emit(redis, "state", "INTAKE"),
        await emit(redis, "agent_start", "demand_pain"),
        await emit(redis, "llm_call", "llm", cost_usd=0.0002),
        await emit(redis, "result", "verdict ready", verdict="GO"),
    ]

    response = await api.get("/runs/run_1/events", headers=auth)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    events = parse(response.text)
    assert [e["id"] for e in events] == ids  # the stream id is the SSE id
    assert [e["event"]["type"] for e in events] == ["state", "agent_start", "llm_call", "result"]
    assert events[2]["event"]["data"] == {"cost_usd": 0.0002} and events[3]["event"]["data"] == {"verdict": "GO"}


async def test_reconnecting_with_last_event_id_resumes_after_it(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    ids = [await emit(redis, "state", f"step {n}") for n in range(4)] + [await emit(redis, "result", "done")]

    response = await api.get("/runs/run_1/events", headers={**auth, "Last-Event-ID": ids[1]})

    events = parse(response.text)
    assert [e["id"] for e in events] == ids[2:]  # nothing repeated, nothing skipped
    assert [e["event"]["message"] for e in events] == ["step 2", "step 3", "done"]


async def test_a_last_event_id_that_is_not_a_stream_id_replays_from_the_start(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    ids = [await emit(redis, "state", "INTAKE"), await emit(redis, "result", "done")]
    response = await api.get("/runs/run_1/events", headers={**auth, "Last-Event-ID": "$; DEL events:run_1"})
    assert [e["id"] for e in parse(response.text)] == ids
    assert start_after(None) == start_after("") == start_after("abc") == "0-0"
    assert start_after(" 1700000000000-3 ") == "1700000000000-3"


async def test_new_events_arrive_while_connected_and_keep_alives_fill_the_quiet_time(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    first = await emit(redis, "state", "EVIDENCE")

    async def finish_later() -> list[str]:
        await asyncio.sleep(0.2)  # four keep-alive periods (0.05 s in the test rules)
        return [await emit(redis, "approval_request", "Search 12 more pages?"), await emit(redis, "result", "done")]

    later = asyncio.create_task(finish_later())
    response = await asyncio.wait_for(api.get("/runs/run_1/events", headers=auth), timeout=5)

    events = parse(response.text)
    assert [e["id"] for e in events] == [first, *(await later)]
    assert [e["event"]["type"] for e in events] == ["state", "approval_request", "result"]
    assert response.text.count(": keep-alive\n\n") >= 2
    quiet = response.text.index(": keep-alive")
    assert response.text.index(first) < quiet < response.text.index("approval_request")


async def test_stream_closes_after_an_error_event_and_sends_nothing_after_it(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    await emit(redis, "state", "SCORE")
    await emit(redis, "error", "budget exceeded")
    await emit(redis, "info", "written after the end")
    events = parse((await api.get("/runs/run_1/events", headers=auth)).text)
    assert [e["event"]["type"] for e in events] == ["state", "error"]


async def test_entries_that_are_not_run_events_are_never_forwarded(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    await redis.xadd("events:run_1", {"data": "not json"})
    await redis.xadd("events:run_1", {"data": json.dumps({"type": "launch_missiles", "message": "x"})})
    await redis.xadd("events:run_1", {"other_field": "no data"})
    good = await emit(redis, "result", "done")
    events = parse((await api.get("/runs/run_1/events", headers=auth)).text)
    assert [e["id"] for e in events] == [good]


async def test_only_the_asked_run_is_streamed(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    await emit(redis, "state", "another run", run_id="run_2")
    await emit(redis, "result", "another run", run_id="run_2")
    mine = await emit(redis, "result", "mine")
    events = parse((await api.get("/runs/run_1/events", headers=auth)).text)
    assert [(e["id"], e["event"]["message"]) for e in events] == [(mine, "mine")]


async def test_a_finished_run_whose_events_are_gone_closes_at_once_with_its_stored_result(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "done", "result": {"verdict": "GO", "score": 73.5}})
    response = await asyncio.wait_for(api.get("/runs/run_1/events", headers=auth), timeout=5)
    events = parse(response.text)
    assert len(events) == 1 and events[0]["id"] is None
    assert events[0]["event"]["type"] == "result" and events[0]["event"]["data"] == {"result": {"verdict": "GO", "score": 73.5}}

    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "failed", "error": "budget exceeded"})
    failed = parse((await asyncio.wait_for(api.get("/runs/run_1/events", headers=auth), timeout=5)).text)
    assert [(e["event"]["type"], e["event"]["message"]) for e in failed] == [("error", "budget exceeded")]


async def test_reconnecting_after_the_result_does_not_hang(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], redis: fakeredis.FakeAsyncRedis
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "done", "result": {"verdict": "GO"}})
    await emit(redis, "state", "CARD")
    last = await emit(redis, "result", "done")
    response = await asyncio.wait_for(api.get("/runs/run_1/events", headers={**auth, "Last-Event-ID": last}), timeout=5)
    assert [e["event"]["type"] for e in parse(response.text)] == ["result"]


async def test_stream_reads_history_in_batches_without_losing_or_repeating(redis: fakeredis.FakeAsyncRedis) -> None:
    ids = [await emit(redis, "info", str(n)) for n in range(7)] + [await emit(redis, "result", "done")]
    seen = [item.id async for item in stream_events(redis, "run_1", None, keepalive_seconds=0.05, batch=3)]
    assert seen == ids


async def test_quiet_stream_yields_keep_alive_comments(redis: fakeredis.FakeAsyncRedis) -> None:
    stream = stream_events(redis, "run_1", None, keepalive_seconds=0.02, batch=10)
    first, second = await anext(stream), await anext(stream)
    assert (first.comment, first.raw_data, second.comment) == ("keep-alive", None, "keep-alive")
    await stream.aclose()
