"""Run records, step results with an input hash, and approval decisions."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi.testclient import TestClient


def input_hash(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def new_run(client: TestClient, user_id: str, run_id: str = "run_90", kind: str = "validate", **extra: Any) -> dict[str, Any]:
    response = client.post("/runs", json={"run_id": run_id, "kind": kind, "user_id": user_id, **extra})
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_run_round_trip_is_a_run_status(client: TestClient, user_id: str) -> None:
    idea_id = client.post("/ideas", json={"user_id": user_id, "title": "T", "text": "idea text"}).json()["id"]
    created = new_run(client, user_id, idea_id=idea_id)
    assert (created["run_id"], created["kind"], created["user_id"], created["status"]) == ("run_90", "validate", user_id, "queued")
    assert created["idea_id"] == idea_id

    patched = client.patch("/runs/run_90", json={
        "status": "waiting_approval", "state": "EVIDENCE",
        "approval": {"action": "deep_search", "message": "Search 12 more pages?", "estimate_cost_usd": 0.02, "estimate_pages": 12},
        "spend": {"run_id": "run_90", "tokens": 1200, "cost_usd": 0.004},
    })
    assert patched.status_code == 200

    fetched = client.get("/runs/run_90").json()
    assert fetched["status"] == "waiting_approval" and fetched["state"] == "EVIDENCE"
    assert fetched["approval"]["estimate_cost_usd"] == 0.02 and fetched["spend"]["tokens"] == 1200
    assert fetched["kind"] == "validate" and fetched["user_id"] == user_id and fetched["idea_id"] == idea_id
    assert fetched["created_at"] and fetched["updated_at"]


def test_patch_changes_only_the_fields_that_were_sent(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    client.patch("/runs/run_90", json={"status": "waiting_answer", "state": "INTAKE",
                                       "questions": [{"id": "q1", "text": "Who is it for?", "why": "demand_pain"}]})
    client.patch("/runs/run_90", json={"status": "running"})
    kept = client.get("/runs/run_90").json()
    assert kept["status"] == "running" and kept["state"] == "INTAKE" and kept["questions"][0]["id"] == "q1"

    client.patch("/runs/run_90", json={"status": "done", "state": "DONE", "questions": [], "result": {"verdict": "GO"}})
    done = client.get("/runs/run_90").json()
    assert done["status"] == "done" and done["questions"] == [] and done["result"] == {"verdict": "GO"}


def test_run_status_is_validated(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    assert client.patch("/runs/run_90", json={"status": "exploded"}).status_code == 422
    assert client.post("/runs", json={"run_id": "run_91", "kind": "party", "user_id": user_id}).status_code == 422
    assert client.post("/runs", json={"run_id": "run_91", "kind": "validate", "user_id": "u_missing"}).status_code == 404
    assert client.get("/runs/run_missing").status_code == 404
    assert client.patch("/runs/run_missing", json={"status": "done"}).status_code == 404


def test_run_id_is_made_when_not_given(client: TestClient, user_id: str) -> None:
    created = client.post("/runs", json={"kind": "discover", "user_id": user_id}).json()
    assert created["run_id"].startswith("run_") and created["idea_id"] is None
    assert client.get(f"/runs/{created['run_id']}").json()["kind"] == "discover"


def test_sending_the_same_run_again_updates_it_and_another_users_run_id_is_refused(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    again = client.post("/runs", json={"run_id": "run_90", "kind": "validate", "user_id": user_id, "status": "running"})
    assert again.status_code == 201 and again.json()["status"] == "running"

    other = client.post("/users", json={"email": "omar@example.com", "password": "another-pass-22"}).json()["user_id"]
    clash = client.post("/runs", json={"run_id": "run_90", "kind": "validate", "user_id": other})
    assert clash.status_code == 409
    assert client.get("/runs/run_90").json()["user_id"] == user_id


def test_step_round_trip_keeps_the_input_hash_so_an_unchanged_step_can_be_skipped(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    assert client.get("/runs/run_90/steps/SCORE").status_code == 404  # never ran

    inputs = {"idea_text": "flashcards from lectures", "profile_version": 2}
    output = {"scores": [{"dimension": "risk", "score": 3.5}], "facts": {"n_sources": 5}}
    stored = client.put("/runs/run_90/steps/SCORE", json={"input_hash": input_hash(inputs), "output": output})
    assert stored.status_code == 200

    step = client.get("/runs/run_90/steps/SCORE").json()
    assert step == {"run_id": "run_90", "name": "SCORE", "input_hash": input_hash(inputs), "output": output}
    assert step["input_hash"] == input_hash(dict(inputs))                              # same inputs: skip
    assert step["input_hash"] != input_hash({**inputs, "profile_version": 3})   # changed inputs: run again


def test_storing_a_step_again_replaces_its_hash_and_output(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    client.put("/runs/run_90/steps/VERDICT", json={"input_hash": "aaa", "output": {"verdict": "PIVOT"}})
    client.put("/runs/run_90/steps/VERDICT", json={"input_hash": "bbb", "output": {"verdict": "GO"}})
    client.put("/runs/run_90/steps/EVIDENCE", json={"input_hash": "ccc", "output": ["card_1#c0"]})

    assert client.get("/runs/run_90/steps/VERDICT").json()["input_hash"] == "bbb"
    assert client.get("/runs/run_90/steps/VERDICT").json()["output"] == {"verdict": "GO"}
    assert client.get("/runs/run_90/steps/EVIDENCE").json()["output"] == ["card_1#c0"]
    assert client.put("/runs/run_missing/steps/VERDICT", json={"input_hash": "x", "output": 1}).status_code == 404
    assert client.put("/runs/run_90/steps/VERDICT", json={"output": 1}).status_code == 422  # no hash, no skip


def test_approval_decisions_are_recorded_per_run(client: TestClient, user_id: str) -> None:
    new_run(client, user_id)
    first = client.post("/approvals", json={"run_id": "run_90", "action": "deep_search", "decision": "declined", "estimate_cost_usd": 0.02})
    assert first.status_code == 201 and first.json()["decided_at"]
    client.post("/approvals", json={"run_id": "run_90", "action": "deep_search", "decision": "approved", "estimate_cost_usd": 0.02})

    listed = client.get("/approvals", params={"run_id": "run_90"}).json()
    assert [(a["action"], a["decision"], a["estimate_cost_usd"]) for a in listed] == [
        ("deep_search", "declined", 0.02), ("deep_search", "approved", 0.02),
    ]
    assert client.post("/approvals", json={"run_id": "run_90", "action": "deep_search", "decision": "maybe"}).status_code == 422
    assert client.post("/approvals", json={"run_id": "run_missing", "action": "x", "decision": "approved"}).status_code == 404
