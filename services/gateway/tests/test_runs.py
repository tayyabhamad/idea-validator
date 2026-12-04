"""Starting runs, reading their status, answering and approving, and the trace and dashboard proxies."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from prometheus_client import REGISTRY

PROFILE = "http://profile:8000"
ORCHESTRATOR = "http://orchestrator:8000"
AGENTOPS = "http://agentops:8000"
USER = "u_sana"
TITLE = "Lecture flashcards"
TEXT = "A browser extension that turns lecture recordings into spaced-repetition flashcards."
IDEA = {"id": "idea_7", "user_id": USER, "title": TITLE, "source": "own", "created_at": "2026-12-04T10:00:00Z",
        "latest_version": 1, "text": TEXT, "latest_verdict": None}
RUN = {"run_id": "run_1", "kind": "validate", "user_id": USER, "idea_id": "idea_7", "status": "running", "state": "SCORE"}


def sent(route: respx.Route) -> Any:
    return json.loads(route.calls.last.request.content)


def started(kind: str) -> float:
    return REGISTRY.get_sample_value("iv_gateway_runs_started_total", {"kind": kind}) or 0.0


def approvals(decision: str) -> float:
    return REGISTRY.get_sample_value("iv_gateway_approvals_total", {"decision": decision}) or 0.0


# --------------------------------------------------------------------------- validate


async def test_validate_creates_the_idea_then_the_run_then_calls_the_orchestrator(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    create_idea = upstream.post(f"{PROFILE}/ideas").respond(201, json=IDEA)
    create_run = upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    before = started("validate")

    response = await api.post("/validate", headers=auth, json={"title": f"  {TITLE} ", "text": TEXT})

    assert response.status_code == 200
    body = response.json()
    assert body["idea_id"] == "idea_7" and body["run_id"].startswith("run_")
    order = [(call.request.method, str(call.request.url)) for call in upstream.calls]
    assert order == [("POST", f"{PROFILE}/ideas"), ("POST", f"{PROFILE}/runs"), ("POST", f"{ORCHESTRATOR}/runs")]

    assert sent(create_idea) == {"user_id": USER, "title": TITLE, "text": TEXT, "source": "own"}
    assert sent(create_run) == {"run_id": body["run_id"], "kind": "validate", "user_id": USER, "idea_id": "idea_7", "status": "queued"}
    assert sent(start) == {  # a RunStart
        "run_id": body["run_id"], "kind": "validate", "user_id": USER,
        "payload": {"idea_id": "idea_7", "version": 1, "title": TITLE, "text": TEXT},
    }
    assert started("validate") - before == 1
    assert 'iv_gateway_runs_started_total{kind="validate"}' in (await api.get("/metrics")).text


async def test_validate_an_existing_idea_runs_on_its_latest_version_without_creating_one(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_7").respond(json={**IDEA, "latest_version": 3})
    create_idea = upstream.post(f"{PROFILE}/ideas").respond(201, json=IDEA)
    upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})

    response = await api.post("/validate", headers=auth, json={"idea_id": "idea_7"})

    assert response.status_code == 200 and response.json()["idea_id"] == "idea_7"
    assert create_idea.call_count == 0
    assert sent(start)["payload"] == {"idea_id": "idea_7", "version": 3, "title": TITLE, "text": TEXT}


@pytest.mark.parametrize(
    "body",
    [
        {"title": TITLE, "text": "too short"},                # under 20 characters
        {"title": TITLE, "text": "x" * 2001},                 # over 2,000 characters
        {"title": "t" * 121, "text": TEXT},                   # title over 120 characters
        {"title": "   ", "text": TEXT},                       # blank title
        {"title": TITLE, "text": " " * 40},                   # only spaces
        {"title": TITLE},                                     # no text
        {"text": TEXT},                                       # no title
        {},                                                   # nothing
        {"idea_id": "idea_7", "title": TITLE, "text": TEXT},  # both forms at once
        {"idea_id": "../users"},                              # not an id
        {"title": 12, "text": ["a list"]},                    # wrong types
    ],
)
async def test_validate_refuses_bad_input_before_anything_is_created(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], body: dict[str, Any]
) -> None:
    response = await api.post("/validate", headers=auth, json=body)
    assert response.status_code == 422
    assert len(upstream.calls) == 0


async def test_text_at_the_limits_is_accepted(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.post(f"{PROFILE}/ideas").respond(201, json=IDEA)
    upstream.post(f"{PROFILE}/runs").respond(201, json={})
    upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    for title, text in (("t" * 120, "x" * 20), ("t", "x" * 2000)):
        assert (await api.post("/validate", headers=auth, json={"title": title, "text": text})).status_code == 200


async def test_a_run_the_orchestrator_does_not_take_is_marked_failed_and_reported_as_502(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.post(f"{PROFILE}/ideas").respond(201, json=IDEA)
    upstream.post(f"{PROFILE}/runs").respond(201, json={})
    upstream.post(f"{ORCHESTRATOR}/runs").respond(503, json={"detail": "starting"})
    mark = upstream.patch(url__regex=rf"{PROFILE}/runs/run_\w+").respond(json={})
    before = started("validate")

    response = await api.post("/validate", headers=auth, json={"title": TITLE, "text": TEXT})

    assert response.status_code == 502 and response.json() == {"detail": "the run could not be started"}
    assert sent(mark) == {"status": "failed", "error": "the run could not be started"}
    assert started("validate") == before


async def test_profile_being_down_is_502_and_no_run_is_started(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.post(f"{PROFILE}/ideas").mock(side_effect=httpx.ConnectError("connection refused"))
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    response = await api.post("/validate", headers=auth, json={"title": TITLE, "text": TEXT})
    assert response.status_code == 502 and start.call_count == 0


# --------------------------------------------------------------------------- discover


async def test_discover_starts_a_run_with_the_optional_wish(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    create_run = upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})

    with_wish = await api.post("/discover", headers=auth, json={"wish": "  something for hostel students "})
    assert with_wish.status_code == 200 and set(with_wish.json()) == {"run_id"}
    assert sent(create_run)["kind"] == "discover" and sent(create_run)["idea_id"] is None
    assert sent(start)["kind"] == "discover" and sent(start)["payload"] == {"wish": "something for hostel students"}

    assert (await api.post("/discover", headers=auth, json={})).status_code == 200
    assert sent(start)["payload"] == {"wish": ""}
    assert (await api.post("/discover", headers=auth)).status_code == 200  # no body at all
    assert (await api.post("/discover", headers=auth, json={"wish": "w" * 501})).status_code == 422


# --------------------------------------------------------------------------- ownership


async def test_another_users_run_is_404_everywhere(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "user_id": "u_omar"})
    upstream.get(f"{PROFILE}/runs/run_9").respond(404, json={"detail": "run not found"})

    for run_id in ("run_1", "run_9"):  # somebody else's and missing look exactly the same
        responses = [
            await api.get(f"/runs/{run_id}", headers=auth),
            await api.get(f"/runs/{run_id}/events", headers=auth),
            await api.get(f"/runs/{run_id}/trace", headers=auth),
            await api.post(f"/runs/{run_id}/answer", headers=auth, json={"answers": {"q1": "students"}}),
            await api.post(f"/runs/{run_id}/approve", headers=auth, json={"approve": True}),
        ]
        assert [r.status_code for r in responses] == [404] * 5
        assert all(r.json() == {"detail": "run not found"} for r in responses)

    asked = {str(call.request.url) for call in upstream.calls}
    assert asked == {f"{PROFILE}/runs/run_1", f"{PROFILE}/runs/run_9"}  # nothing was forwarded


async def test_validating_another_users_idea_is_404(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_8").respond(json={**IDEA, "id": "idea_8", "user_id": "u_omar"})
    response = await api.post("/validate", headers=auth, json={"idea_id": "idea_8"})
    assert response.status_code == 404 and response.json() == {"detail": "idea not found"}
    assert len(upstream.calls) == 1


# --------------------------------------------------------------------------- status


async def test_run_status_is_the_orchestrators_while_it_has_the_run(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "queued", "state": ""})
    upstream.get(f"{ORCHESTRATOR}/runs/run_1").respond(json={
        "run_id": "run_1", "kind": "validate", "status": "waiting_answer", "state": "INTAKE",
        "questions": [{"id": "q1", "text": "Who is it for?", "why": "demand_pain"}],
    })
    body = (await api.get("/runs/run_1", headers=auth)).json()
    assert (body["status"], body["state"], body["user_id"]) == ("waiting_answer", "INTAKE", USER)
    assert body["questions"][0]["id"] == "q1"


async def test_run_status_falls_back_to_the_stored_record(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "done", "state": "DONE", "result": {"verdict": "GO"}})
    upstream.get(f"{ORCHESTRATOR}/runs/run_1").respond(404, json={"detail": "unknown run"})
    body = (await api.get("/runs/run_1", headers=auth)).json()
    assert (body["status"], body["result"]) == ("done", {"verdict": "GO"})

    upstream.get(f"{ORCHESTRATOR}/runs/run_1").mock(side_effect=httpx.ConnectError("connection refused"))
    assert (await api.get("/runs/run_1", headers=auth)).json()["status"] == "done"


# --------------------------------------------------------------------------- answer and approve


async def test_answers_are_forwarded_to_the_orchestrator(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "waiting_answer"})
    forward = upstream.post(f"{ORCHESTRATOR}/runs/run_1/answer").respond(json={"run_id": "run_1", "kind": "validate", "status": "running"})

    response = await api.post("/runs/run_1/answer", headers=auth, json={"answers": {"q1": "  University students. "}})

    assert response.status_code == 200 and response.json()["status"] == "running"
    assert sent(forward) == {"answers": {"q1": "University students."}}

    for bad in ({}, {"answers": {}}, {"answers": {"q1": ""}}, {"answers": {"q1": "x" * 1001}}, {"answers": ["q1"]}):
        assert (await api.post("/runs/run_1/answer", headers=auth, json=bad)).status_code == 422
    assert forward.call_count == 1


@pytest.mark.parametrize(("approve", "decision"), [(True, "approved"), (False, "declined")])
async def test_approval_is_forwarded_and_the_decision_is_recorded_in_profile(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], approve: bool, decision: str
) -> None:
    prompt = {"action": "deep_search", "message": "Search 12 more pages?", "estimate_cost_usd": 0.02, "estimate_pages": 12}
    upstream.get(f"{PROFILE}/runs/run_1").respond(json={**RUN, "status": "running"})
    upstream.get(f"{ORCHESTRATOR}/runs/run_1").respond(json={
        "run_id": "run_1", "kind": "validate", "status": "waiting_approval", "state": "EVIDENCE", "approval": prompt,
    })
    forward = upstream.post(f"{ORCHESTRATOR}/runs/run_1/approve").respond(json={"run_id": "run_1", "kind": "validate", "status": "running"})
    record = upstream.post(f"{PROFILE}/approvals").respond(201, json={})
    before = approvals(decision)

    response = await api.post("/runs/run_1/approve", headers=auth, json={"approve": approve})

    assert response.status_code == 200 and response.json()["status"] == "running"
    assert sent(forward) == {"approve": approve}
    assert sent(record) == {"run_id": "run_1", "action": "deep_search", "decision": decision, "estimate_cost_usd": 0.02}
    assert approvals(decision) - before == 1
    assert (await api.post("/runs/run_1/approve", headers=auth, json={"approve": "perhaps"})).status_code == 422


async def test_a_decision_the_orchestrator_refuses_is_not_recorded(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    upstream.get(f"{ORCHESTRATOR}/runs/run_1").respond(json={"run_id": "run_1", "kind": "validate", "status": "running"})
    upstream.post(f"{ORCHESTRATOR}/runs/run_1/approve").respond(409, json={"detail": "run is not waiting for approval"})
    record = upstream.post(f"{PROFILE}/approvals").respond(201, json={})

    response = await api.post("/runs/run_1/approve", headers=auth, json={"approve": True})

    assert response.status_code == 409 and response.json() == {"detail": "run is not waiting for approval"}
    assert record.call_count == 0


# --------------------------------------------------------------------------- trace and operations


async def test_trace_and_ops_summary_are_read_from_agentops(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/runs/run_1").respond(json=RUN)
    upstream.get(f"{AGENTOPS}/runs/run_1/trace").respond(json=[
        {"run_id": "run_1", "step_id": 1, "agent": "orchestrator", "kind": "decision", "latency_ms": 4},
        {"run_id": "run_1", "step_id": 2, "parent_step": 1, "agent": "demand_pain", "kind": "llm_call",
         "model": "anthropic/claude-haiku-5.5", "tokens_in": 900, "tokens_out": 120, "cost_usd": 0.00015},
    ])
    upstream.get(f"{AGENTOPS}/summary").respond(json={"cost_per_verdict_usd": 0.021, "cache_hit_rate": 0.4})

    trace = await api.get("/runs/run_1/trace", headers=auth)
    assert trace.status_code == 200
    assert [(step["step_id"], step["agent"], step["kind"]) for step in trace.json()] == [
        (1, "orchestrator", "decision"), (2, "demand_pain", "llm_call"),
    ]
    summary = await api.get("/ops/summary", headers=auth)
    assert summary.json() == {"cost_per_verdict_usd": 0.021, "cache_hit_rate": 0.4}

    upstream.get(f"{AGENTOPS}/summary").respond(500, json={"detail": "boom"})
    assert (await api.get("/ops/summary", headers=auth)).status_code == 502
