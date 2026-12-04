"""Demand and pain scorer: features on fixtures, the evidence facts, blending, thin and empty evidence."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from iv_validators.demand_pain import compute_features, queries, source_facts
from iv_validators.main import app

from ivcommon.schemas import EvidenceItem, IdeaInput, Niche, ScorerResult, TraceRecord

client = TestClient(app)
TRENDS = {"rising": 1.0, "flat": 0.5, "saturated": 0.3}


def run(body: dict[str, Any]) -> ScorerResult:
    response = client.post("/score/demand_pain", json=body)
    assert response.status_code == 200
    return ScorerResult.model_validate(response.json())


def test_features_count_cards_platforms_complaints_and_trend(pool: list[EvidenceItem]) -> None:
    niche = Niche(id="n1", name="Developer tools", trend_slope=0.18, trend_label="rising")
    features = compute_features(pool, niche, TRENDS)
    assert features == {
        "n_cards": 6, "n_platforms": 4, "n_complaints": 3, "trend_growth": 0.18, "trend_score": 1.0,
        "trend_label": "rising", "niche": "Developer tools",
    }
    # No matching niche: the trend features are missing, not zero.
    no_niche = compute_features(pool[:2], None, TRENDS)
    assert (no_niche["n_cards"], no_niche["n_complaints"], no_niche["trend_growth"], no_niche["trend_score"]) == (2, 2, None, None)
    saturated = Niche(id="n2", name="Note apps", trend_slope=-0.02, trend_label="saturated")
    assert compute_features(pool, saturated, TRENDS)["trend_score"] == 0.3


def test_sources_are_distinct_cards_with_distinct_urls(make_item: Callable[..., EvidenceItem]) -> None:
    evidence = [
        make_item("hn_1", "one"), make_item("hn_1", "second chunk of the same card", chunk=1),
        make_item("gh_2", "two", source="github"),
    ]
    mirror = make_item("hn_9", "the same page under another card id").model_copy(update={"url": evidence[0].url})
    assert source_facts(evidence) == (2, 2)
    assert source_facts([*evidence, mirror]) == (2, 2)
    assert source_facts([]) == (0, 0)


def test_the_scorer_runs_its_own_queries(body: dict[str, Any]) -> None:
    planned = queries(IdeaInput(**body["idea"]))
    assert [kinds for _, kinds in planned] == [["complaint"], None]
    assert all("GitHub issue thread" in query for query, _ in planned)


def test_score_blends_model_and_features_and_fills_the_evidence_facts(
    stack: Any, body: dict[str, Any], traces: list[TraceRecord]
) -> None:
    stack.model_scores["demand_pain"] = 2.0
    result = run(body)

    assert result.scorer == "demand_pain" and [s.dimension for s in result.scores] == ["demand_pain"]
    score = result.scores[0]
    # features give 5 x (0.30 x 0.867 + 0.25 x 1 + 0.30 x 0.7 + 0.15 x 1) = 4.35; 0.6 x 2 + 0.4 x 4.35 = 2.94
    assert score.features["feature_score"] == pytest.approx(4.35, abs=0.01)
    assert score.features["model_score"] == 2.0
    assert score.score == 3.0 and not score.abstained
    assert score.confidence == 0.8  # six cards: the model's confidence is kept
    assert score.rubric_version == "demand_pain@v1" and score.model == "scorer-lora@v1"
    assert score.reason == "model judgment for demand_pain"
    assert (result.facts.n_sources, result.facts.n_platforms) == (6, 4)

    # Every cited id came from this scorer's own retrieval.
    retrieved = {item.evidence_id for item in result.evidence}
    assert score.evidence_ids and set(score.evidence_ids) <= retrieved
    assert len(result.evidence) == 7

    # What the scoring model was asked: only the rubric's features, and evidence from kb.
    asked = stack.scored_for("demand_pain")
    assert asked["features"] == {"n_cards": 6, "n_platforms": 4, "n_complaints": 3, "trend_growth": 0.18, "trend_score": 1.0}
    assert {e["evidence_id"] for e in asked["evidence"]} <= retrieved and asked["run_id"] == "run_9"
    assert [s["filters"]["kinds"] for s in stack.searches] == [["complaint"], None]

    # Trace: one decision step for the scorer, and each kb search is a tool_call under it.
    decision = next(r for r in traces if r.kind == "decision")
    assert decision.agent == "validators.demand_pain" and decision.parent_step == 3
    assert decision.output["scores"] == {"demand_pain": 3.0}
    searches = [r for r in traces if r.kind == "tool_call" and r.tool == "kb.search"]
    assert len(searches) == 2 and all(r.parent_step == decision.step_id for r in searches)
    assert asked["parent_step"] == decision.step_id
    assert {r.tool for r in traces if r.kind == "tool_call"} == {"kb.search", "analyst.niches_match", "scorer.score"}


def test_thin_evidence_lowers_the_confidence(stack: Any, body: dict[str, Any]) -> None:
    stack.pool = [stack.pool[0], stack.pool[3]]  # two cards
    score = run(body).scores[0]
    assert score.features["n_cards"] == 2 and score.features["model_confidence"] == 0.8
    assert score.confidence == 0.4  # 0.8 x max(0.5, 2 / 4)


def test_empty_source_gives_an_abstained_score(stack: Any, body: dict[str, Any], traces: list[TraceRecord]) -> None:
    """Behaviour test "empty source": kb returns nothing, so there is nothing to cite."""
    stack.pool = []
    result = run(body)
    score = result.scores[0]
    assert score.abstained and score.score is None and score.evidence_ids == [] and score.confidence == 0
    assert score.reason.startswith("abstained:") and score.rubric_version == "demand_pain@v1"
    assert score.features["n_cards"] == 0  # the numbers are still shown on the card
    assert (result.facts.n_sources, result.facts.n_platforms) == (0, 0) and result.evidence == []
    assert stack.scored == []  # the scoring model was never asked
    assert next(r for r in traces if r.kind == "decision").output["scores"] == {"demand_pain": None}


def test_a_failing_kb_is_treated_as_no_evidence(stack: Any, body: dict[str, Any], traces: list[TraceRecord]) -> None:
    """Behaviour test "tool timeout": the search fails, the scorer abstains instead of crashing."""
    stack.kb_status = 500
    score = run(body).scores[0]
    assert score.abstained and stack.scored == []
    failed = [r for r in traces if r.tool == "kb.search"]
    assert len(failed) == 2 and all(r.error and r.error.startswith("kb search failed") for r in failed)


def test_analyst_down_leaves_the_trend_out_but_still_scores(stack: Any, body: dict[str, Any]) -> None:
    stack.niches = None
    score = run(body).scores[0]
    assert score.features["trend_score"] is None and not score.abstained
    # the three remaining terms are rescaled: 5 x (0.26 + 0.25 + 0.21) / 0.85 = 4.24; 0.6 x 4 + 0.4 x 4.24 = 4.09
    assert score.features["feature_score"] == pytest.approx(4.24, abs=0.01) and score.score == 4.0
    assert "trend_score" not in stack.scored_for("demand_pain")["features"]


@pytest.mark.parametrize(
    "reply",
    [
        lambda body: httpx.Response(200, json={"dimension": body["dimension"], "abstained": True, "score": None}),
        lambda body: httpx.Response(500, text="scorer crashed"),
        lambda body: httpx.Response(200, json={
            "dimension": body["dimension"], "score": 4, "confidence": 0.9, "evidence_ids": ["not_retrieved#c0"],
        }),
        lambda body: httpx.Response(200, json={"dimension": body["dimension"], "score": 9, "evidence_ids": ["hn_1#c0"]}),
    ],
    ids=["model abstains", "scorer down", "cites an id that was not retrieved", "score out of range"],
)
def test_no_valid_model_judgment_means_abstain(stack: Any, body: dict[str, Any], reply: Any) -> None:
    stack.scorer_reply = reply
    result = run(body)
    score = result.scores[0]
    assert score.abstained and score.score is None and score.evidence_ids == []
    assert result.facts.n_sources == 6  # the facts are computed in code and do not depend on the model
