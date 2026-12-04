"""The gateway against the real profile service, both in-process (SQLite in memory, fakeredis).

The other tests mock profile, so they would keep passing if the two services stopped agreeing on
a path or a field name. Here only the orchestrator is mocked.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import fakeredis
import httpx
import pytest
import respx
from argon2 import PasswordHasher
from iv_profile import db as profile_db
from iv_profile import kv as profile_kv
from iv_profile.main import app as profile_app
from iv_profile.services import users as profile_users

from ivcommon.schemas import DIMENSIONS

PROFILE = "http://profile:8000"
ORCHESTRATOR = "http://orchestrator:8000"
TEXT = "A browser extension that turns lecture recordings into spaced-repetition flashcards."
OPTION = {"change": "Raise competition from 2 to 3", "kind": "score", "dimension": "competition",
          "from_score": 2.0, "to_score": 3.0, "new_score": 73.5, "new_verdict": "GO", "new_stability": "STABLE"}


@pytest.fixture
def profile_service(upstream: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Route every call to http://profile:8000 into the real profile app."""
    monkeypatch.setattr(profile_users, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    profile_users._decoy_hash.cache_clear()
    engine = profile_db.make_engine("sqlite://")
    profile_db.configure(engine)
    profile_db.run_migrations(engine)
    profile_kv.configure(fakeredis.FakeRedis(decode_responses=True))
    upstream.route(host="profile").mock(side_effect=respx.ASGIHandler(profile_app))
    yield
    profile_db.dispose()
    profile_kv.configure(None)


@pytest.fixture
async def as_orchestrator(profile_service: None) -> AsyncIterator[httpx.AsyncClient]:
    """What the orchestrator does to profile during a run: store verdicts, update the run record."""
    transport = httpx.ASGITransport(app=profile_app)
    async with httpx.AsyncClient(transport=transport, base_url=PROFILE) as client:
        yield client


async def sign_up(api: httpx.AsyncClient, email: str) -> dict[str, str]:
    response = await api.post("/auth/register", json={"email": email, "password": "correct-horse-9"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def verdict(idea_id: str, version: int, label: str, score: float, run_id: str, competition: float = 2.0, **extra: Any) -> dict[str, Any]:
    scores = {"demand_pain": 3.5, "competition": competition, "differentiation": 3.0, "feasibility": 4.0, "risk": 3.5, "learning": 4.5}
    return {
        "idea_id": idea_id, "version": version, "run_id": run_id, "verdict": label, "stability": "STABLE", "score": score,
        "confidence": 0.74, "scores": [{"dimension": d, "score": scores[d], "confidence": 0.8, "evidence_ids": ["card_1#c0"]} for d in DIMENSIONS],
        **extra,
    }


async def test_sign_up_log_in_and_edit_the_profile(api: httpx.AsyncClient, upstream: respx.MockRouter, profile_service: None) -> None:
    sana = await sign_up(api, "sana@example.com")
    again = await api.post("/auth/register", json={"email": "sana@example.com", "password": "another-password-1"})
    assert again.status_code == 409 and again.json() == {"detail": "email already registered"}

    login = await api.post("/auth/login", json={"email": "Sana@example.com", "password": "correct-horse-9"})
    assert login.status_code == 200
    assert (await api.post("/auth/login", json={"email": "sana@example.com", "password": "wrong"})).status_code == 401
    assert (await api.post("/auth/login", json={"email": "nobody@example.com", "password": "correct-horse-9"})).status_code == 401

    mine = (await api.get("/profile", headers=sana)).json()
    assert mine["user_id"] == login.json()["user_id"] and mine["version"] == 1
    edited = await api.put("/profile", headers=sana, json={"skills": ["python", "react"], "goal": "portfolio", "team_size": 2})
    assert edited.status_code == 200 and edited.json()["version"] == 2
    partial = (await api.put("/profile", headers=sana, json={"hours_per_week": 6})).json()
    assert (partial["version"], partial["skills"], partial["goal"], partial["hours_per_week"]) == (3, ["python", "react"], "portfolio", 6)


async def test_a_validation_from_start_to_history(
    api: httpx.AsyncClient, upstream: respx.MockRouter, as_orchestrator: httpx.AsyncClient
) -> None:
    sana = await sign_up(api, "sana@example.com")
    omar = await sign_up(api, "omar@example.com")
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    upstream.get(url__regex=rf"{ORCHESTRATOR}/runs/run_\w+$").respond(404, json={"detail": "unknown run"})

    # Validate: the idea, its first version and the run record now exist in profile.
    started = (await api.post("/validate", headers=sana, json={"title": "Lecture flashcards", "text": TEXT})).json()
    run_id, idea_id = started["run_id"], started["idea_id"]
    run_start = json.loads(start.calls.last.request.content)
    assert run_start["payload"] == {"idea_id": idea_id, "version": 1, "title": "Lecture flashcards", "text": TEXT}
    status = (await api.get(f"/runs/{run_id}", headers=sana)).json()
    assert (status["status"], status["kind"], status["user_id"]) == ("queued", "validate", run_start["user_id"])

    # Nobody else can see the run or the idea.
    for path in (f"/runs/{run_id}", f"/runs/{run_id}/events", f"/ideas/{idea_id}/versions"):
        assert (await api.get(path, headers=omar)).status_code == 404
    assert (await api.post("/validate", headers=omar, json={"idea_id": idea_id})).status_code == 404
    assert (await api.get("/ideas", headers=omar)).json() == []

    # The orchestrator stops to ask for approval; it records the user's decision in profile when it resumes.
    prompt = {"action": "deep_search", "message": "Search 12 more pages?", "estimate_cost_usd": 0.02, "estimate_pages": 12}
    patched = await as_orchestrator.patch(f"/runs/{run_id}", json={"status": "waiting_approval", "state": "EVIDENCE", "approval": prompt})
    assert patched.status_code == 200
    waiting = (await api.get(f"/runs/{run_id}", headers=sana)).json()
    assert waiting["status"] == "waiting_approval" and waiting["approval"]["estimate_cost_usd"] == 0.02
    upstream.post(f"{ORCHESTRATOR}/runs/{run_id}/approve").respond(json={"run_id": run_id, "kind": "validate", "status": "running"})
    assert (await api.post(f"/runs/{run_id}/approve", headers=sana, json={"approve": True})).status_code == 200
    decision = {"run_id": run_id, "action": "deep_search", "decision": "approved", "estimate_cost_usd": 0.02}
    assert (await as_orchestrator.post("/approvals", json=decision)).status_code == 201
    recorded = (await as_orchestrator.get("/approvals", params={"run_id": run_id})).json()
    assert [(a["action"], a["decision"], a["estimate_cost_usd"]) for a in recorded] == [("deep_search", "approved", 0.02)]

    # The run finishes: verdict stored, run record done.
    stored = await as_orchestrator.post("/verdicts", json=verdict(idea_id, 1, "PIVOT", 61.0, run_id, what_would_make_go=[OPTION]))
    assert stored.status_code == 201
    await as_orchestrator.patch(f"/runs/{run_id}", json={"status": "done", "state": "DONE", "approval": None, "result": {"verdict": "PIVOT"}})
    done = (await api.get(f"/runs/{run_id}", headers=sana)).json()
    assert (done["status"], done["approval"], done["result"]) == ("done", None, {"verdict": "PIVOT"})
    closing = await api.get(f"/runs/{run_id}/events", headers=sana)  # its events are gone: the stream ends at once
    assert '"type":"result"' in closing.text and '"verdict":"PIVOT"' in closing.text

    # History shows the idea with its verdict.
    history = (await api.get("/ideas", headers=sana)).json()
    assert [(i["id"], i["latest_version"], i["latest_verdict"]["verdict"]) for i in history] == [(idea_id, 1, "PIVOT")]

    # What-if with the verdict's own first suggestion starts a run that carries the change.
    whatif = await api.post(f"/ideas/{idea_id}/whatif", headers=sana, json={"option_index": 0})
    assert whatif.status_code == 200
    whatif_start = json.loads(start.calls.last.request.content)
    assert whatif_start["kind"] == "whatif" and whatif_start["payload"]["version"] == 1
    assert whatif_start["payload"]["change"] == {"dimension": "competition", "new_score": 3.0, "note": "Raise competition from 2 to 3"}
    whatif_run = (await as_orchestrator.get(f"/runs/{whatif.json()['run_id']}")).json()
    assert (whatif_run["kind"], whatif_run["idea_id"], whatif_run["status"]) == ("whatif", idea_id, "queued")

    # The what-if run stores its verdict as version 2: the next version appears in the history.
    await as_orchestrator.post("/verdicts", json=verdict(idea_id, 2, "GO", 73.5, whatif.json()["run_id"], competition=3.0))
    versions = (await api.get(f"/ideas/{idea_id}/versions", headers=sana)).json()
    assert [(v["version"], v["verdict"]["verdict"], v["verdict"]["score"]) for v in versions] == [(1, "PIVOT", 61.0), (2, "GO", 73.5)]
    assert versions[1]["text"] == TEXT

    # A second idea, then both side by side.
    other = (await api.post("/validate", headers=sana, json={"title": "Hostel mess menu bot", "text": "A chat bot that posts the hostel mess menu every morning."})).json()
    compared = (await api.get(f"/compare?a={idea_id}&b={other['idea_id']}", headers=sana)).json()
    assert (compared["a"]["version"], compared["a"]["verdict"], compared["a"]["score"]) == (2, "GO", 73.5)
    assert (compared["b"]["title"], compared["b"]["verdict"]) == ("Hostel mess menu bot", None)
    assert [row["dimension"] for row in compared["dimensions"]] == list(DIMENSIONS)
    assert compared["dimensions"][1]["a"] == {"score": 3.0, "confidence": 0.8}
    assert (await api.get(f"/compare?a={idea_id}&b={other['idea_id']}", headers=omar)).status_code == 404


async def test_a_run_the_orchestrator_refuses_is_stored_as_failed(
    api: httpx.AsyncClient, upstream: respx.MockRouter, as_orchestrator: httpx.AsyncClient
) -> None:
    sana = await sign_up(api, "sana@example.com")
    upstream.post(f"{ORCHESTRATOR}/runs").respond(503, json={"detail": "starting"})
    upstream.get(url__regex=rf"{ORCHESTRATOR}/runs/run_\w+$").respond(404, json={})

    assert (await api.post("/discover", headers=sana, json={"wish": "something for hostel students"})).status_code == 502

    create_run = next(call for call in upstream.calls if str(call.request.url) == f"{PROFILE}/runs")
    run_id = json.loads(create_run.request.content)["run_id"]
    record = (await as_orchestrator.get(f"/runs/{run_id}")).json()
    assert (record["kind"], record["status"], record["error"]) == ("discover", "failed", "the run could not be started")
    assert (await api.get(f"/runs/{run_id}", headers=sana)).json()["status"] == "failed"
