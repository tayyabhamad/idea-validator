"""Competition and differentiation scorer: competitor strength, duplicate detection, gaps, two scores."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from iv_validators.competition_differentiation import build_products, compute_features, find_duplicates, strength
from iv_validators.config import validator_settings
from iv_validators.main import app
from iv_validators.text import name_ratio, similarity, tokens

from ivcommon.schemas import DuplicateHit, EvidenceItem, Gap, IdeaCard, IdeaInput, ScorerResult, TraceRecord

client = TestClient(app)
SETTINGS = validator_settings()
CONFIG = SETTINGS["competition"]


def run(body: dict[str, Any]) -> ScorerResult:
    response = client.post("/score/competition_differentiation", json=body)
    assert response.status_code == 200
    return ScorerResult.model_validate(response.json())


def products_of(pool: list[EvidenceItem]) -> list[EvidenceItem]:
    return [item for item in pool if item.kind == "product"]


def test_text_similarity_and_name_ratio() -> None:
    idea = tokens("A tool that turns a long GitHub issue thread into a short status summary for maintainers")
    clone = tokens("Turns long GitHub issue threads into a short status summary for maintainers.")
    other = tokens("Hosted continuous integration for mobile teams.")
    assert similarity(idea, clone) == 1.0 and similarity(idea, other) == 0.0 and similarity(idea, []) == 0.0
    assert tokens("planner planning issues issue") == {"plan", "issu"}
    assert name_ratio("Invoice chaser for freelancers", "InvoiceChaser") == 1.0  # the name sits whole inside the title
    assert name_ratio("Study Buddy", "StudyBud") >= 0.85
    assert name_ratio("Calendar", "Calendly") < 0.85
    assert name_ratio("ThreadDigest", "IssueDigest") < 0.85


def test_competitor_strength_comes_from_stage_funding_and_popularity(cards: dict[str, IdeaCard]) -> None:
    assert strength(None, CONFIG) == 0.3  # nothing known
    assert strength(cards["ph_4"], CONFIG) == pytest.approx(0.541, abs=0.002)  # launched 0.5, 420 votes 0.54
    assert strength(cards["gh_5"], CONFIG) == pytest.approx(0.905, abs=0.002)  # 5,200 stars
    assert strength(cards["yc_6"], CONFIG) == pytest.approx(0.767, abs=0.002)  # 2M USD
    archived = cards["gh_5"].model_copy(update={"stage": "archived"})
    assert strength(archived, CONFIG) == 0.05  # a stopped project is weak whatever its stars
    plain = IdeaCard(id="x", name="x", source="hackernews", url="u")
    assert strength(plain, CONFIG) == 0.3


def test_features_on_fixtures(
    body: dict[str, Any], pool: list[EvidenceItem], cards: dict[str, IdeaCard], gaps: list[Gap]
) -> None:
    idea = IdeaInput(**body["idea"])
    products = build_products(idea, products_of(pool), cards, CONFIG)
    assert [p.card_id for p in products] == ["ph_4", "gh_5", "yc_6"]  # closest first
    assert [p.similarity for p in products] == [pytest.approx(0.636, abs=0.002), pytest.approx(0.224, abs=0.002), 0.0]

    duplicates = find_duplicates(products, CONFIG)
    complaints = [item for item in pool if item.kind == "complaint"]
    competition, differentiation = compute_features(idea, products, complaints, gaps, duplicates, SETTINGS)

    assert competition["n_competitors"] == 2  # ShipFast CI is not similar
    assert competition["n_strong_competitors"] == 1  # triage-bot (5,200 stars)
    assert competition["n_products_found"] == 3
    assert competition["max_similarity"] == pytest.approx(0.636, abs=0.002)
    assert competition["n_duplicates"] == 1 and competition["duplicates"] == ["IssueDigest"]
    assert [c["name"] for c in competition["top_competitors"]] == ["IssueDigest", "triage-bot"]

    assert differentiation["n_unmet_complaints"] == 3
    assert differentiation["n_gaps"] == 1 and differentiation["gaps"][0].startswith("Maintainers cannot follow")
    assert differentiation["n_duplicates"] == 1

    # The analyst did not answer: the gap count is missing, not zero.
    assert compute_features(idea, products, complaints, None, duplicates, SETTINGS)[1]["n_gaps"] is None
    # No products at all.
    alone, _ = compute_features(idea, [], [], [], [], SETTINGS)
    assert (alone["n_competitors"], alone["n_strong_competitors"], alone["max_similarity"]) == (0, 0, 0.0)


def test_duplicate_detection(
    body: dict[str, Any], pool: list[EvidenceItem], cards: dict[str, IdeaCard], make_item: Callable[..., EvidenceItem]
) -> None:
    idea = IdeaInput(**body["idea"])

    # 1. A very similar summary for the same user.
    by_summary = find_duplicates(build_products(idea, products_of(pool), cards, CONFIG), CONFIG)
    assert by_summary == [DuplicateHit(name="IssueDigest", url="https://producthunt.example/ph_4", card_id="ph_4")]

    # 2. The same summary for a different user is not a duplicate.
    for_lawyers = {**cards, "ph_4": cards["ph_4"].model_copy(update={"customer": "law firms"})}
    assert find_duplicates(build_products(idea, products_of(pool), for_lawyers, CONFIG), CONFIG) == []

    # 3. A very similar name, even when the description differs.
    twin = make_item("ph_8", "Weekly newsletters for maintainers of open-source projects.", name="Thread Digest", source="producthunt")
    by_name = find_duplicates(build_products(idea, [twin], {}, CONFIG), CONFIG)
    assert [hit.name for hit in by_name] == ["Thread Digest"] and by_name[0].card_id == "ph_8"

    # 4. Without the full card, the retrieved quote stands in for the summary.
    quote_only = make_item("gh_9", "Turns a long GitHub issue thread into a short status summary for maintainers.", name="sumbot")
    assert [hit.card_id for hit in find_duplicates(build_products(idea, [quote_only], {}, CONFIG), CONFIG)] == ["gh_9"]

    # 5. A related but different product is not flagged.
    assert find_duplicates(build_products(idea, [pool[5], pool[6]], cards, CONFIG), CONFIG) == []


def test_scorer_returns_two_scores_and_the_duplicates(stack: Any, body: dict[str, Any], traces: list[TraceRecord]) -> None:
    result = run(body)
    assert [s.dimension for s in result.scores] == ["competition", "differentiation"]
    competition, differentiation = result.scores

    # competition: the feature score is capped at 1.5 by the duplicate; 0.6 x 4 + 0.4 x 1.5 = 3.0
    assert competition.features["feature_score"] == 1.5 and competition.score == 3.0
    # differentiation: capped at 2.0 by the duplicate; 0.6 x 4 + 0.4 x 2.0 = 3.2
    assert differentiation.features["feature_score"] == 2.0 and differentiation.score == 3.0
    assert competition.rubric_version == "competition@v1" and differentiation.rubric_version == "differentiation@v1"
    assert result.facts.duplicates == [DuplicateHit(name="IssueDigest", url="https://producthunt.example/ph_4", card_id="ph_4")]

    retrieved = {item.evidence_id for item in result.evidence}
    for score in result.scores:
        assert score.evidence_ids and set(score.evidence_ids) <= retrieved and not score.abstained

    # Competition is judged on product cards only; differentiation also sees the complaints.
    by_id = {item.evidence_id: item for item in result.evidence}
    asked_competition = stack.scored_for("competition")
    assert {by_id[e["evidence_id"]].kind for e in asked_competition["evidence"]} == {"product"}
    assert {by_id[e["evidence_id"]].kind for e in stack.scored_for("differentiation")["evidence"]} == {"product", "complaint"}
    # Only the rubric's numeric features go to the model: no card names or other retrieved text.
    assert set(asked_competition["features"]) == {"n_competitors", "n_strong_competitors", "max_similarity", "n_duplicates"}
    assert set(stack.scored_for("differentiation")["features"]) == {"n_unmet_complaints", "n_gaps", "max_similarity", "n_duplicates"}

    tools = [r.tool for r in traces if r.kind == "tool_call"]
    assert tools.count("kb.search") == 3 and tools.count("kb.card") == 3
    assert tools.count("analyst.niches_match") == 1 and tools.count("analyst.gaps") == 1 and tools.count("scorer.score") == 2
    assert [r.agent for r in traces if r.kind == "decision"] == ["validators.competition_differentiation"]


def test_without_products_or_complaints_both_scores_abstain(stack: Any, body: dict[str, Any]) -> None:
    stack.pool = []
    result = run(body)
    assert [s.abstained for s in result.scores] == [True, True]
    assert result.facts.duplicates == [] and stack.scored == []


def test_card_lookup_failure_falls_back_to_the_retrieved_text(stack: Any, body: dict[str, Any]) -> None:
    stack.cards = {}
    result = run(body)
    competition = result.scores[0]
    assert not competition.abstained and competition.features["n_strong_competitors"] == 0  # strength unknown: 0.3
    assert competition.features["n_competitors"] == 2
