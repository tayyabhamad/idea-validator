"""HTTP tests for the validators service, including the merge of four results into six scores."""

from __future__ import annotations

import json
from typing import Any

import httpx
from fastapi.testclient import TestClient
from iv_validators.main import SCORERS, app

from ivcommon.clients import ServiceError
from ivcommon.schemas import (
    DIMENSIONS,
    DimensionScore,
    DuplicateHit,
    ScorerResult,
    StudentProfile,
    TraceRecord,
    VerdictFacts,
    VerdictRequest,
)

client = TestClient(app)
NAMES = ["demand_pain", "competition_differentiation", "feasibility_learning", "risk"]


def test_health_and_ready() -> None:
    assert client.get("/health").json() == {"status": "ok", "service": "validators"}
    assert client.get("/ready").json() == {"ready": True, "service": "validators"}


def test_the_four_scorers_are_registered() -> None:
    assert list(SCORERS) == NAMES


def test_unknown_scorer_and_bad_body_are_rejected(stack: Any, body: dict[str, Any]) -> None:
    assert client.post("/score/vibes", json=body).status_code == 422
    assert client.post("/score/risk", json={"run_id": "r"}).status_code == 422


def test_a_budget_refusal_is_passed_on_as_409_and_never_scored_as_an_abstention(stack: Any, body: dict[str, Any]) -> None:
    """Out of budget, the run has to stop and ask the user. A 200 with abstained scores would let it reach a verdict."""
    refusal = {"detail": "budget_exceeded", "exceeded": ["cost_usd"]}
    # The scoring model passes the tool layer's refusal on: every scorer does the same.
    stack.scorer_reply = lambda asked: httpx.Response(409, json=refusal)
    for name in NAMES:
        response = client.post(f"/score/{name}", json=body)
        assert response.status_code == 409 and response.json() == refusal, name
    # The component pick asks the tool layer itself.
    stack.scorer_reply = None
    stack.components = ServiceError(409, json.dumps(refusal))
    response = client.post("/score/feasibility_learning", json=body)
    assert response.status_code == 409 and response.json() == refusal
    # Any other failure of the scoring model is still an abstention, as before.
    stack.components = ["web_ui"]
    stack.scorer_reply = lambda asked: httpx.Response(500, text="scorer is down")
    scores = client.post("/score/risk", json=body).json()["scores"]
    assert [score["abstained"] for score in scores] == [True]


def test_four_results_merge_into_six_dimension_scores(stack: Any, body: dict[str, Any], traces: list[TraceRecord]) -> None:
    results = [ScorerResult.model_validate(client.post(f"/score/{name}", json=body).json()) for name in NAMES]
    assert [result.scorer for result in results] == NAMES

    # Six scores, one per dimension, each from exactly one scorer.
    scores: list[DimensionScore] = [score for result in results for score in result.scores]
    assert sorted(score.dimension for score in scores) == sorted(DIMENSIONS)
    assert [len(result.scores) for result in results] == [1, 2, 2, 1]
    for result in results:
        retrieved = {item.evidence_id for item in result.evidence}
        for score in result.scores:
            assert not score.abstained and score.score is not None
            assert score.score * 2 == int(score.score * 2) and 0 <= score.score <= 5  # on the half-point grid
            assert 0 < score.confidence <= 1
            assert score.evidence_ids and set(score.evidence_ids) <= retrieved  # own retrieval only
            assert score.rubric_version == f"{score.dimension}@v1" and score.model == "scorer-lora@v1"
            assert score.features and score.reason

    # Each scorer fills only its own facts, so merging them is a plain union.
    demand, competition, feasibility, risk = (result.facts for result in results)
    facts = VerdictFacts(
        n_sources=demand.n_sources, n_platforms=demand.n_platforms, duplicates=competition.duplicates,
        effort_hours=feasibility.effort_hours, risk_blockers=risk.risk_blockers,
    )
    assert facts == VerdictFacts(
        n_sources=6, n_platforms=4, effort_hours=76, risk_blockers=[],
        duplicates=[DuplicateHit(name="IssueDigest", url="https://producthunt.example/ph_4", card_id="ph_4")],
    )
    assert (competition.n_sources, competition.effort_hours, risk.duplicates, demand.risk_blockers) == (0, None, [], [])

    # The merged result is a valid request for the Verdict Engine (M11).
    request = VerdictRequest(
        idea_id=body["idea"]["idea_id"], run_id=body["run_id"], profile=StudentProfile(**body["profile"]),
        scores=scores, facts=facts,
    )
    assert {score.dimension: score.score for score in request.scores} == {
        "demand_pain": 4.0, "competition": 3.0, "differentiation": 3.0, "feasibility": 3.5, "learning": 3.5, "risk": 3.5,
    }

    # One decision step per scorer, all under the caller's step.
    decisions = [record for record in traces if record.kind == "decision"]
    assert [record.agent for record in decisions] == [f"validators.{name}" for name in NAMES]
    assert all(record.parent_step == 3 and record.run_id == "run_9" for record in decisions)
    assert len(stack.scored) == 6  # one model judgment per dimension


def test_empty_knowledge_base_gives_six_abstentions_but_keeps_the_computed_facts(stack: Any, body: dict[str, Any]) -> None:
    stack.pool = []
    results = [ScorerResult.model_validate(client.post(f"/score/{name}", json=body).json()) for name in NAMES]
    scores = [score for result in results for score in result.scores]
    assert len(scores) == 6 and all(score.abstained and score.score is None and not score.evidence_ids for score in scores)
    assert results[0].facts.n_sources == 0 and results[2].facts.effort_hours == 76
    assert stack.scored == []


def test_metrics_count_scores_and_abstentions(stack: Any, body: dict[str, Any]) -> None:
    client.post("/score/risk", json=body)
    stack.pool = []
    client.post("/score/risk", json=body)
    text = client.get("/metrics").text
    assert 'iv_validators_scores_total{dimension="risk"}' in text
    assert 'iv_validators_abstained_total{dimension="risk",why="no_evidence"}' in text
