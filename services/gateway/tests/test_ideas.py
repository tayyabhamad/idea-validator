"""History, versions, the side-by-side comparison, and the challenge and what-if runs."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx

from ivcommon.schemas import DIMENSIONS

PROFILE = "http://profile:8000"
ORCHESTRATOR = "http://orchestrator:8000"
USER = "u_sana"
TEXT = "A browser extension that turns lecture recordings into spaced-repetition flashcards."


def idea(idea_id: str, title: str = "Lecture flashcards", user_id: str = USER, latest_version: int = 1) -> dict[str, Any]:
    return {"id": idea_id, "user_id": user_id, "title": title, "source": "own", "created_at": "2026-12-04T10:00:00Z",
            "latest_version": latest_version, "text": TEXT, "latest_verdict": None}


def verdict(idea_id: str, version: int, label: str, score: float, scores: dict[str, float], **extra: Any) -> dict[str, Any]:
    return {
        "idea_id": idea_id, "version": version, "run_id": f"run_{version}", "verdict": label, "stability": "STABLE",
        "score": score, "confidence": 0.74,
        "scores": [{"dimension": d, "score": s, "confidence": 0.8, "evidence_ids": ["card_1#c0"]} for d, s in scores.items()],
        **extra,
    }


def sent(route: respx.Route) -> Any:
    return json.loads(route.calls.last.request.content)


SCORES_A = {"demand_pain": 3.5, "competition": 2.0, "differentiation": 3.0, "feasibility": 4.0, "risk": 3.5, "learning": 4.5}
SCORES_B = {"demand_pain": 4.0, "competition": 3.0, "differentiation": 2.5, "feasibility": 2.0, "risk": 3.5}  # no learning score


# --------------------------------------------------------------------------- history


async def test_history_lists_only_the_token_users_ideas(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    listing = upstream.get(f"{PROFILE}/ideas").respond(json=[
        {**idea("idea_2", "Hostel mess menu bot"), "latest_verdict": None},
        {**idea("idea_1", latest_version=2),
         "latest_verdict": {"version": 2, "verdict": "GO", "stability": "STABLE", "score": 73.5, "confidence": 0.74, "run_id": "run_2"}},
    ])
    response = await api.get("/ideas?user_id=u_omar", headers=auth)  # a user id in the query is ignored

    assert response.status_code == 200
    assert listing.calls.last.request.url.params["user_id"] == USER
    first, second = response.json()
    assert (first["id"], first["latest_verdict"]) == ("idea_2", None)
    assert (second["latest_version"], second["latest_verdict"]["verdict"], second["latest_verdict"]["score"]) == (2, "GO", 73.5)


async def test_versions_come_with_their_verdicts(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1", latest_version=2))
    upstream.get(f"{PROFILE}/ideas/idea_1/versions").respond(json=[
        {"idea_id": "idea_1", "version": 1, "text": TEXT, "change_note": "", "created_at": "2026-12-04T10:00:00Z",
         "verdict": verdict("idea_1", 1, "PIVOT", 61.0, SCORES_A)},
        {"idea_id": "idea_1", "version": 2, "text": TEXT, "change_note": "narrower scope", "created_at": "2026-12-04T11:00:00Z",
         "verdict": None},
    ])
    versions = (await api.get("/ideas/idea_1/versions", headers=auth)).json()
    assert [(v["version"], v["verdict"]["verdict"] if v["verdict"] else None) for v in versions] == [(1, "PIVOT"), (2, None)]
    assert len(versions[0]["verdict"]["scores"]) == 6


async def test_another_users_idea_is_404_everywhere(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1"))
    upstream.get(f"{PROFILE}/ideas/idea_8").respond(json=idea("idea_8", user_id="u_omar"))
    upstream.get(f"{PROFILE}/ideas/idea_9").respond(404, json={"detail": "idea not found"})

    for idea_id in ("idea_8", "idea_9"):
        responses = [
            await api.get(f"/ideas/{idea_id}/versions", headers=auth),
            await api.post(f"/ideas/{idea_id}/challenge", headers=auth, json={"dimension": "risk"}),
            await api.post(f"/ideas/{idea_id}/whatif", headers=auth, json={"option_index": 0}),
            await api.get(f"/compare?a=idea_1&b={idea_id}", headers=auth),
            await api.get(f"/compare?a={idea_id}&b=idea_1", headers=auth),
        ]
        assert [r.status_code for r in responses] == [404] * 5
        assert all(r.json() == {"detail": "idea not found"} for r in responses)
    assert all("/verdicts" not in str(call.request.url) and call.request.method == "GET" for call in upstream.calls)


# --------------------------------------------------------------------------- compare


async def test_compare_puts_the_latest_verdicts_side_by_side_on_all_six_dimensions(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1", "Lecture flashcards"))
    upstream.get(f"{PROFILE}/ideas/idea_2").respond(json=idea("idea_2", "Hostel mess menu bot"))
    upstream.get(f"{PROFILE}/verdicts", params={"idea_id": "idea_1"}).respond(json=[
        verdict("idea_1", 1, "PIVOT", 61.0, {**SCORES_A, "competition": 1.0}),
        verdict("idea_1", 2, "GO", 73.5, SCORES_A),  # the newest is the one compared
    ])
    upstream.get(f"{PROFILE}/verdicts", params={"idea_id": "idea_2"}).respond(json=[verdict("idea_2", 1, "NO-GO", 44.0, SCORES_B)])

    response = await api.get("/compare?a=idea_1&b=idea_2", headers=auth)

    assert response.status_code == 200
    body = response.json()
    assert body["a"] == {"idea_id": "idea_1", "title": "Lecture flashcards", "version": 2, "verdict": "GO",
                         "stability": "STABLE", "score": 73.5, "confidence": 0.74}
    assert (body["b"]["title"], body["b"]["verdict"], body["b"]["score"]) == ("Hostel mess menu bot", "NO-GO", 44.0)
    assert [row["dimension"] for row in body["dimensions"]] == list(DIMENSIONS)
    rows = {row["dimension"]: row for row in body["dimensions"]}
    assert rows["competition"] == {"dimension": "competition", "a": {"score": 2.0, "confidence": 0.8},
                                   "b": {"score": 3.0, "confidence": 0.8}, "delta": 1.0}
    assert rows["feasibility"]["delta"] == -2.0 and rows["risk"]["delta"] == 0.0
    assert rows["learning"] == {"dimension": "learning", "a": {"score": 4.5, "confidence": 0.8},
                                "b": {"score": None, "confidence": None}, "delta": None}


async def test_compare_with_an_idea_that_has_no_verdict_yet(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1"))
    upstream.get(f"{PROFILE}/ideas/idea_2").respond(json=idea("idea_2", "Not validated yet"))
    upstream.get(f"{PROFILE}/verdicts", params={"idea_id": "idea_1"}).respond(json=[verdict("idea_1", 1, "GO", 73.5, SCORES_A)])
    upstream.get(f"{PROFILE}/verdicts", params={"idea_id": "idea_2"}).respond(json=[])

    body = (await api.get("/compare?a=idea_1&b=idea_2", headers=auth)).json()
    assert body["b"] == {"idea_id": "idea_2", "title": "Not validated yet", "version": None, "verdict": None,
                         "stability": None, "score": None, "confidence": None}
    assert len(body["dimensions"]) == 6 and all(row["delta"] is None for row in body["dimensions"])


async def test_compare_needs_two_valid_ids(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    assert (await api.get("/compare?a=idea_1", headers=auth)).status_code == 422
    assert (await api.get("/compare?a=idea_1&b=../users", headers=auth)).status_code == 422
    assert len(upstream.calls) == 0


# --------------------------------------------------------------------------- challenge


async def test_challenge_starts_a_challenge_run_on_the_idea(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1", latest_version=2))
    create_run = upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})

    response = await api.post("/ideas/idea_1/challenge", headers=auth, json={"dimension": "competition", "claim": " Notion already does this. "})

    assert response.status_code == 200 and response.json()["run_id"].startswith("run_")
    assert (sent(create_run)["kind"], sent(create_run)["idea_id"]) == ("challenge", "idea_1")
    assert sent(start)["kind"] == "challenge"
    assert sent(start)["payload"] == {"idea_id": "idea_1", "version": 2, "title": "Lecture flashcards", "text": TEXT,
                                      "dimension": "competition", "claim": "Notion already does this."}

    for bad in ({}, {"dimension": "vibes"}, {"dimension": "risk", "claim": "c" * 501}):
        assert (await api.post("/ideas/idea_1/challenge", headers=auth, json=bad)).status_code == 422
    assert start.call_count == 1


# --------------------------------------------------------------------------- what-if


OPTIONS = [
    {"change": "Raise competition from 2 to 3", "kind": "score", "dimension": "competition", "from_score": 2.0, "to_score": 3.0,
     "new_score": 73.5, "new_verdict": "GO", "new_stability": "STABLE"},
    {"change": "Cut scope by about 40 h, to what fits in 240 h", "kind": "hours", "new_score": 71.0},
]


async def test_whatif_by_option_index_sends_the_verdicts_own_suggestion(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1"))
    upstream.get(f"{PROFILE}/verdicts").respond(json=[verdict("idea_1", 1, "PIVOT", 61.0, SCORES_A, what_would_make_go=OPTIONS)])
    create_run = upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})

    response = await api.post("/ideas/idea_1/whatif", headers=auth, json={"option_index": 0})

    assert response.status_code == 200 and response.json()["idea_id"] == "idea_1"
    assert sent(create_run)["kind"] == "whatif"
    payload = sent(start)["payload"]
    assert (payload["idea_id"], payload["version"], payload["option_index"]) == ("idea_1", 1, 0)
    assert payload["option"]["change"] == "Raise competition from 2 to 3"
    assert payload["change"] == {"dimension": "competition", "new_score": 3.0, "note": "Raise competition from 2 to 3"}

    await api.post("/ideas/idea_1/whatif", headers=auth, json={"option_index": 1})
    hours = sent(start)["payload"]
    assert hours["option"]["kind"] == "hours" and "change" not in hours  # nothing to turn into numbers here

    out_of_range = await api.post("/ideas/idea_1/whatif", headers=auth, json={"option_index": 2})
    assert out_of_range.status_code == 422 and start.call_count == 2


async def test_whatif_with_a_change_spelled_out(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1", latest_version=3))
    upstream.get(f"{PROFILE}/verdicts").respond(json=[verdict("idea_1", 2, "PIVOT", 61.0, SCORES_A)])
    upstream.post(f"{PROFILE}/runs").respond(201, json={})
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})

    response = await api.post("/ideas/idea_1/whatif", headers=auth, json={"hours_per_week": 14, "team_size": 3})

    assert response.status_code == 200
    payload = sent(start)["payload"]
    assert payload["version"] == 2  # the version the latest verdict belongs to
    assert payload["change"] == {"hours_per_week": 14.0, "team_size": 3, "note": ""} and "option_index" not in payload


@pytest.mark.parametrize(
    "body",
    [
        {},                                                       # neither form
        {"option_index": 0, "dimension": "risk", "new_score": 4},  # both forms
        {"option_index": -1},
        {"dimension": "risk"},                                    # a dimension without its new score
        {"new_score": 4},                                         # a score without its dimension
        {"dimension": "risk", "new_score": 9},                    # scores are 0 to 5
        {"dimension": "vibes", "new_score": 3},
        {"team_size": 0},
    ],
)
async def test_whatif_refuses_bad_input(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str], body: dict[str, Any]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1"))
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    assert (await api.post("/ideas/idea_1/whatif", headers=auth, json=body)).status_code == 422
    assert start.call_count == 0


async def test_whatif_needs_a_verdict_to_start_from(api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]) -> None:
    upstream.get(f"{PROFILE}/ideas/idea_1").respond(json=idea("idea_1"))
    upstream.get(f"{PROFILE}/verdicts").respond(json=[])
    start = upstream.post(f"{ORCHESTRATOR}/runs").respond(202, json={})
    response = await api.post("/ideas/idea_1/whatif", headers=auth, json={"option_index": 0})
    assert response.status_code == 409 and response.json() == {"detail": "the idea has no verdict yet"}
    assert start.call_count == 0
