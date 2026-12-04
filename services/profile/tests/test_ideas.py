"""Ideas, versions, stored verdicts and conversations."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from iv_profile import db
from iv_profile.models import DimensionScoreRow
from sqlalchemy import select
from sqlalchemy.orm import Session

from ivcommon.schemas import DIMENSIONS

TEXT_V1 = "A browser extension that turns lecture recordings into spaced-repetition flashcards."
TEXT_V2 = "The same extension, limited to recordings from one university's lecture portal."


def verdict_body(idea_id: str, version: int, label: str = "PIVOT", score: float = 61.0, run_id: str = "run_1") -> dict[str, Any]:
    return {
        "idea_id": idea_id, "version": version, "run_id": run_id, "verdict": label, "stability": "STABLE",
        "score": score, "confidence": 0.74,
        "scores": [
            {"dimension": dim, "score": 3.0 + 0.25 * i, "confidence": 0.8, "evidence_ids": [f"card_{i}#c0"]}
            for i, dim in enumerate(DIMENSIONS)
        ],
        "versions": {"engine": "m11@v1", "rubrics": "r1", "profile_weights": "w1"},
    }


def new_idea(client: TestClient, user_id: str, title: str = "Lecture flashcards", text: str | None = TEXT_V1) -> dict[str, Any]:
    body: dict[str, Any] = {"user_id": user_id, "title": title}
    if text is not None:
        body["text"] = text
    response = client.post("/ideas", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_idea_is_created_with_its_first_version(client: TestClient, user_id: str) -> None:
    idea = new_idea(client, user_id)
    assert idea["source"] == "own" and idea["latest_version"] == 1 and idea["text"] == TEXT_V1
    fetched = client.get(f"/ideas/{idea['id']}").json()
    assert fetched["user_id"] == user_id and fetched["text"] == TEXT_V1 and fetched["latest_verdict"] is None


def test_idea_source_is_own_or_generated_only(client: TestClient, user_id: str) -> None:
    generated = client.post("/ideas", json={"user_id": user_id, "title": "From Discover", "source": "generated"})
    assert generated.status_code == 201 and generated.json()["source"] == "generated"
    assert generated.json()["latest_version"] == 0  # no text yet
    assert client.post("/ideas", json={"user_id": user_id, "title": "x", "source": "stolen"}).status_code == 422
    assert client.post("/ideas", json={"user_id": "u_missing", "title": "x"}).status_code == 404


def test_version_history_shows_each_version_with_its_verdict(client: TestClient, user_id: str) -> None:
    idea_id = new_idea(client, user_id)["id"]
    second = client.post(f"/ideas/{idea_id}/versions", json={"text": TEXT_V2, "change_note": "narrower scope"})
    assert second.status_code == 201 and second.json()["version"] == 2
    third = client.post(f"/ideas/{idea_id}/versions", json={"text": TEXT_V2 + " Plus exports."})
    assert third.json()["version"] == 3

    assert client.post("/verdicts", json=verdict_body(idea_id, 1, "PIVOT", 61.0)).status_code == 201
    assert client.post("/verdicts", json=verdict_body(idea_id, 2, "GO", 73.5, run_id="run_2")).status_code == 201

    history = client.get(f"/ideas/{idea_id}/versions").json()
    assert [v["version"] for v in history] == [1, 2, 3]
    assert [v["text"] for v in history][:2] == [TEXT_V1, TEXT_V2]
    assert history[1]["change_note"] == "narrower scope"
    assert history[0]["verdict"]["verdict"] == "PIVOT" and history[0]["verdict"]["score"] == 61.0
    assert history[1]["verdict"]["verdict"] == "GO" and history[1]["verdict"]["run_id"] == "run_2"
    assert len(history[1]["verdict"]["scores"]) == 6
    assert history[2]["verdict"] is None  # version 3 has not been validated


def test_a_later_verdict_for_the_same_version_replaces_the_earlier_one_in_the_history(
    client: TestClient, user_id: str
) -> None:
    idea_id = new_idea(client, user_id)["id"]
    client.post("/verdicts", json=verdict_body(idea_id, 1, "GO", 71.0, run_id="run_validate"))
    client.post("/verdicts", json=verdict_body(idea_id, 1, "PIVOT", 66.0, run_id="run_challenge"))

    assert client.get(f"/ideas/{idea_id}/versions").json()[0]["verdict"]["run_id"] == "run_challenge"
    stored = client.get("/verdicts", params={"idea_id": idea_id}).json()
    assert [v["run_id"] for v in stored] == ["run_validate", "run_challenge"]  # both are kept, oldest first


def test_verdicts_are_read_by_idea_and_by_version(client: TestClient, user_id: str) -> None:
    idea_id = new_idea(client, user_id)["id"]
    client.post(f"/ideas/{idea_id}/versions", json={"text": TEXT_V2})
    client.post("/verdicts", json=verdict_body(idea_id, 1, "PIVOT", 61.0))
    client.post("/verdicts", json=verdict_body(idea_id, 2, "GO", 73.5))

    assert [v["version"] for v in client.get("/verdicts", params={"idea_id": idea_id}).json()] == [1, 2]
    only_second = client.get("/verdicts", params={"idea_id": idea_id, "version": 2}).json()
    assert len(only_second) == 1 and only_second[0]["verdict"] == "GO"
    assert only_second[0]["versions"] == {"engine": "m11@v1", "rubrics": "r1", "profile_weights": "w1"}
    assert client.get("/verdicts", params={"idea_id": "idea_missing"}).status_code == 404


def test_storing_a_verdict_writes_one_row_per_dimension(client: TestClient, user_id: str) -> None:
    idea_id = new_idea(client, user_id)["id"]
    verdict_id = client.post("/verdicts", json=verdict_body(idea_id, 1)).json()["id"]
    with Session(db.engine()) as session:
        rows = session.scalars(select(DimensionScoreRow).where(DimensionScoreRow.verdict_id == verdict_id)).all()
    assert {row.dimension for row in rows} == set(DIMENSIONS)
    by_dimension = {row.dimension: row for row in rows}
    assert by_dimension["demand_pain"].score == 3.0 and by_dimension["demand_pain"].evidence_ids == ["card_0#c0"]


def test_a_verdict_for_a_new_version_creates_that_version(client: TestClient, user_id: str) -> None:
    """A what-if stores a verdict as the next version: the history must show it even if nobody posted the version."""
    idea_id = new_idea(client, user_id)["id"]
    client.post("/verdicts", json=verdict_body(idea_id, 1, "PIVOT", 61.0))
    client.post("/verdicts", json=verdict_body(idea_id, 2, "GO", 73.5, run_id="run_whatif"))

    history = client.get(f"/ideas/{idea_id}/versions").json()
    assert [v["version"] for v in history] == [1, 2]
    assert history[1]["text"] == TEXT_V1 and "run_whatif" in history[1]["change_note"]
    assert history[1]["verdict"]["verdict"] == "GO"


def test_verdict_for_an_unknown_idea_is_404_and_a_bad_verdict_is_422(client: TestClient, user_id: str) -> None:
    assert client.post("/verdicts", json=verdict_body("idea_missing", 1)).status_code == 404
    idea_id = new_idea(client, user_id)["id"]
    assert client.post("/verdicts", json={**verdict_body(idea_id, 1), "verdict": "MAYBE"}).status_code == 422


def test_ideas_are_listed_per_user_with_their_latest_verdict(client: TestClient, user_id: str) -> None:
    other = client.post("/users", json={"email": "omar@example.com", "password": "another-pass-22"}).json()["user_id"]
    first = new_idea(client, user_id, "Lecture flashcards")["id"]
    second = new_idea(client, user_id, "Hostel mess menu bot")["id"]
    new_idea(client, other, "Someone else's idea")
    client.post("/verdicts", json=verdict_body(first, 1, "PIVOT", 61.0))
    client.post("/verdicts", json=verdict_body(first, 2, "GO", 73.5))

    listed = {idea["id"]: idea for idea in client.get("/ideas", params={"user_id": user_id}).json()}
    assert set(listed) == {first, second}
    assert listed[first]["latest_version"] == 2
    assert listed[first]["latest_verdict"] == {
        "version": 2, "verdict": "GO", "stability": "STABLE", "score": 73.5, "confidence": 0.74, "run_id": "run_1",
    }
    assert listed[second]["latest_verdict"] is None and listed[second]["latest_version"] == 1
    assert client.get("/ideas").status_code == 422  # user_id is required


def test_unknown_idea_is_404(client: TestClient) -> None:
    assert client.get("/ideas/idea_missing").status_code == 404
    assert client.get("/ideas/idea_missing/versions").status_code == 404
    assert client.post("/ideas/idea_missing/versions", json={"text": "anything"}).status_code == 404


def test_conversation_keeps_questions_and_answers_in_order(client: TestClient, user_id: str) -> None:
    idea_id = new_idea(client, user_id)["id"]
    assert client.get(f"/conversations/{idea_id}").json() == {"idea_id": idea_id, "turns": []}

    asked = client.post(f"/conversations/{idea_id}/turns", json={
        "role": "assistant", "text": "Who pays for this?", "question_id": "q1", "run_id": "run_1", "why": "demand_pain",
    })
    assert asked.status_code == 201
    client.post(f"/conversations/{idea_id}/turns", json={"role": "user", "text": "Students, monthly.", "question_id": "q1"})

    turns = client.get(f"/conversations/{idea_id}").json()["turns"]
    assert [(t["role"], t["text"]) for t in turns] == [("assistant", "Who pays for this?"), ("user", "Students, monthly.")]
    assert turns[0]["question_id"] == "q1" and turns[0]["why"] == "demand_pain" and turns[0]["ts"]
    assert client.post("/conversations/idea_missing/turns", json={"role": "user", "text": "x"}).status_code == 404
