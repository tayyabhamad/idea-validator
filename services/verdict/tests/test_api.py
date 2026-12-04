"""HTTP tests for the Verdict Engine service."""

from __future__ import annotations

from fastapi.testclient import TestClient
from iv_verdict.main import app

client = TestClient(app)

BODY = {
    "idea_id": "idea_5",
    "version": 1,
    "run_id": "run_90",
    "profile": {"user_id": "u_12", "goal": "portfolio", "hours_per_week": 10, "weeks_available": 12, "team_size": 2},
    "scores": [
        {"dimension": "demand_pain", "score": 3.5, "confidence": 0.8, "evidence_ids": ["card_a#c0"]},
        {"dimension": "competition", "score": 2.0, "confidence": 0.8, "evidence_ids": ["card_b#c0"]},
        {"dimension": "differentiation", "score": 3.0, "confidence": 0.8, "evidence_ids": ["card_c#c0"]},
        {"dimension": "feasibility", "score": 4.0, "confidence": 0.8, "evidence_ids": ["card_d#c0"]},
        {"dimension": "risk", "score": 3.5, "confidence": 0.8, "evidence_ids": ["card_e#c0"]},
        {"dimension": "learning", "score": 4.5, "confidence": 0.8, "evidence_ids": ["card_f#c0"]},
    ],
    "facts": {"n_sources": 5, "n_platforms": 2, "effort_hours": 100},
}


def test_health_and_ready() -> None:
    assert client.get("/health").json() == {"status": "ok", "service": "verdict"}
    assert client.get("/ready").status_code == 200


def test_verdict_endpoint_returns_the_worked_example() -> None:
    response = client.post("/verdict", json=BODY)
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "GO" and body["stability"] == "BORDERLINE" and body["score"] == 70.5
    assert body["sensitivity"]["runs"] == 14
    assert body["weakest_dimension"] == "competition"


def test_whatif_endpoint_creates_the_next_version() -> None:
    response = client.post("/whatif", json={"base": BODY, "change": {"dimension": "competition", "new_score": 3.0}})
    body = response.json()
    assert (body["version"], body["verdict"], body["stability"], body["score"]) == (2, "GO", "STABLE", 73.5)


def test_invalid_score_is_rejected() -> None:
    bad = {**BODY, "scores": [{**BODY["scores"][0], "score": 7}]}
    assert client.post("/verdict", json=bad).status_code == 422


def test_unknown_dimension_is_rejected() -> None:
    bad = {**BODY, "scores": [{"dimension": "vibes", "score": 3}]}
    assert client.post("/verdict", json=bad).status_code == 422


def test_config_endpoint_shows_the_rules_in_force() -> None:
    body = client.get("/config").json()
    assert body["thresholds"] == {"T_go": 70.0, "T_no": 50.0, "floor": 1.5}
    assert body["versions"]["engine"] == "m11@v1"


def test_metrics_endpoint_counts_verdicts() -> None:
    client.post("/verdict", json=BODY)
    assert "iv_verdicts_total" in client.get("/metrics").text
