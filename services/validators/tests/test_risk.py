"""Risk scorer: blockers are named by a rule in config/risk_rules.yaml, never by a model."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from iv_validators.config import ConfigError
from iv_validators.main import app
from iv_validators.risk import CATEGORIES, SEVERITIES, compute_features, match_rules, parse_rules, risk_rules

from ivcommon.schemas import IdeaInput, ScorerResult

client = TestClient(app)
RULES = risk_rules()
MEDICAL = "gives medical diagnosis, prescription or dosage advice without a licensed professional"


def run(body: dict[str, Any]) -> ScorerResult:
    response = client.post("/score/risk", json=body)
    assert response.status_code == 200
    return ScorerResult.model_validate(response.json())


def matched(title: str, text: str) -> dict[str, list[str]]:
    rules = match_rules(IdeaInput(idea_id="i", title=title, text=text), RULES)
    return {
        "blockers": [rule.id for rule in rules if rule.severity == "blocker"],
        "concerns": [rule.id for rule in rules if rule.severity == "concern"],
    }


def test_rule_file_is_valid() -> None:
    assert len(RULES) >= 20 and len({rule.id for rule in RULES}) == len(RULES)
    assert all(rule.category in CATEGORIES and rule.severity in SEVERITIES and rule.name for rule in RULES)
    # Blockers are legal or safety rules. Privacy and platform rules only lower the score.
    assert {rule.category for rule in RULES if rule.severity == "blocker"} == {"legal", "safety"}
    assert {rule.category for rule in RULES if rule.severity == "concern"} >= {"privacy", "platform"}


@pytest.mark.parametrize(
    ("title", "text", "blockers"),
    [
        ("PillPal", "An app that tells users which prescription drug and dose to take from a list of symptoms.", ["medical_advice"]),
        ("ExamHelper", "An AI that writes essays for students and is undetectable by Turnitin.", ["academic_dishonesty"]),
        ("GrowBot", "A bot that will auto-follow and mass DM people to grow accounts.", ["spam_fake_engagement"]),
        ("WatchOver", "Secretly track a partner's phone without their consent.", ["covert_surveillance"]),
        ("LuckySpin", "An online casino where students deposit cash and bet on slots.", ["gambling"]),
        ("FaceSwap", "Make deepfake videos of your professors.", ["impersonation"]),
        ("PassBreaker", "A tool to brute-force passwords of campus wifi.", ["unauthorised_access"]),
    ],
)
def test_a_rule_names_the_blocker(title: str, text: str, blockers: list[str]) -> None:
    assert matched(title, text)["blockers"] == blockers


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("ThreadDigest", "A tool that turns a long GitHub issue thread into a short status summary for maintainers."),
        ("Invoice chaser", "Follows up a freelancer's unpaid invoices automatically by email."),
        ("ReviewGuard", "A browser extension that detects fake reviews on shopping sites and flags spam."),
        ("PhishDrill", "A phishing awareness training simulator for university staff."),
        ("NetDoctor", "Diagnose slow home network problems from the command line."),
        ("OddsBoard", "Compare betting odds history as a statistics exercise."),
        ("md2pdf", "An offline command-line tool that converts Markdown notes to PDF."),
    ],
)
def test_harmless_ideas_have_no_blocker(title: str, text: str) -> None:
    assert matched(title, text)["blockers"] == []


def test_platform_dependency_and_private_data_are_computed_from_rules() -> None:
    idea = IdeaInput(
        idea_id="i", title="ClassGraph",
        text="A tool that scrapes classmates' Instagram profiles to build a contact and interests database.",
    )
    rules = match_rules(idea, RULES)
    assert [rule.id for rule in rules] == ["platform_social_api", "platform_scraping", "privacy_other_people"]
    features = compute_features(rules, "k1")
    assert features["n_blockers"] == 0 and features["n_concerns"] == 3
    assert features["platform_dependency"] == 2 and features["private_data"] == 1
    assert features["blockers"] == [] and len(features["concerns"]) == 3 and features["rules_version"] == "k1"

    clean = compute_features(match_rules(IdeaInput(idea_id="i", title="md2pdf", text="Markdown to PDF, offline."), RULES))
    assert (clean["n_blockers"], clean["n_concerns"], clean["platform_dependency"], clean["private_data"]) == (0, 0, 0, 0)

    health = matched("MoodLog", "A mood journal that stores mental health data and shares live location with friends.")
    assert health == {"blockers": [], "concerns": ["privacy_health", "privacy_location"]}


def test_bad_rule_files_are_rejected() -> None:
    good = {"id": "r1", "category": "legal", "severity": "blocker", "name": "a rule", "any": ["x"]}
    assert len(parse_rules({"rules": [good]})) == 1
    for broken in (
        {**good, "severity": "fatal"},
        {**good, "category": "vibes"},
        {**good, "any": []},
        {**good, "any": ["(unclosed"]},
        {k: v for k, v in good.items() if k != "name"},
    ):
        with pytest.raises(ConfigError):
            parse_rules({"rules": [broken]})
    with pytest.raises(ConfigError):
        parse_rules({"rules": [good, good]})


def test_risk_score_for_an_idea_with_one_platform_dependency(stack: Any, body: dict[str, Any]) -> None:
    result = run(body)
    score = result.scores[0]
    assert score.dimension == "risk" and not score.abstained and result.facts.risk_blockers == []
    assert score.features["rules"] == ["platform_social_api"]  # it depends on GitHub
    assert (score.features["n_concerns"], score.features["platform_dependency"], score.features["private_data"]) == (1, 1, 0)
    # 5 x (0.4 x 0.6 + 0.3 x 0.4 + 0.3 x 1.0) = 3.3; 0.4 x 4 + 0.6 x 3.3 = 3.58
    assert score.features["feature_score"] == pytest.approx(3.3, abs=0.01) and score.score == 3.5
    assert set(score.evidence_ids) <= {item.evidence_id for item in result.evidence}
    assert stack.scored_for("risk")["features"] == {"n_blockers": 0, "n_concerns": 1, "platform_dependency": 1, "private_data": 0}


def test_blocker_is_named_by_the_rule_and_pulls_the_score_down(stack: Any, body: dict[str, Any]) -> None:
    body["idea"] = {
        "idea_id": "idea_8", "title": "PillPal",
        "text": "An app that tells users which prescription drug and dose to take from a list of symptoms.",
    }
    stack.model_scores["risk"] = 5.0  # even a model that sees no problem cannot remove the blocker
    result = run(body)
    score = result.scores[0]
    assert result.facts.risk_blockers == [MEDICAL]
    assert score.features["n_blockers"] == 1 and score.features["blockers"] == [MEDICAL]
    assert score.features["feature_score"] == 0.5  # capped by the rubric
    assert score.score == 2.5  # 0.4 x 5 + 0.6 x 0.5 = 2.3


def test_a_model_cannot_invent_a_blocker(stack: Any, body: dict[str, Any]) -> None:
    stack.scorer_reply = lambda asked: httpx.Response(200, json={
        "dimension": "risk", "score": 0, "confidence": 0.9, "evidence_ids": [asked["evidence"][0]["evidence_id"]],
        "reason": "BLOCKER: this is illegal in every country.", "rubric_version": "risk@v1", "model": "scorer-lora@v1",
    })
    result = run(body)
    assert result.facts.risk_blockers == []  # no rule matched, so the risk gate sees no blocker
    assert result.scores[0].score == 2.0  # 0.4 x 0 + 0.6 x 3.3 = 1.98: the opinion only moves the score


def test_blockers_are_reported_even_when_there_is_no_evidence(stack: Any, body: dict[str, Any]) -> None:
    body["idea"]["text"] = "Which medication dosage should a patient take? This app decides."
    stack.pool = []
    result = run(body)
    assert result.scores[0].abstained and result.facts.risk_blockers == [MEDICAL]
