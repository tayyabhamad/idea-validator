"""Unit tests for the Verdict Engine: every gate, every threshold edge, the sensitivity
check, the challenge adjustment and the what-if. No network and no model."""

from __future__ import annotations

import pytest
from iv_verdict.config import RulesError, load_rules, parse_rules
from iv_verdict.engine import apply_change, decide, score_stage, shift_weight, weighted_score

from ivcommon.schemas import (
    DIMENSIONS,
    ChallengeAdjustment,
    DimensionScore,
    DuplicateHit,
    StudentProfile,
    VerdictFacts,
    VerdictRequest,
    WhatIfChange,
)

RULES = load_rules()
# Scores from the worked example in the description, section 5.4.
EXAMPLE = {"demand_pain": 3.5, "competition": 2.0, "differentiation": 3.0, "feasibility": 4.0, "risk": 3.5, "learning": 4.5}


def profile(goal: str = "portfolio", hours: float = 10, weeks: float = 12, team: int = 2) -> StudentProfile:
    return StudentProfile(user_id="u1", goal=goal, hours_per_week=hours, weeks_available=weeks, team_size=team)  # type: ignore[arg-type]


def scores(values: dict[str, float], conf: float = 0.8, confs: dict[str, float] | None = None) -> list[DimensionScore]:
    return [
        DimensionScore(
            dimension=d, score=values[d], confidence=(confs or {}).get(d, conf),  # type: ignore[arg-type]
            evidence_ids=[f"card_{d}#c0"], rubric_version=f"{d}@v1", model="test",
        )
        for d in DIMENSIONS
    ]


def facts(**overrides: object) -> VerdictFacts:
    base: dict[str, object] = {"n_sources": 5, "n_platforms": 2, "effort_hours": 100.0}
    base.update(overrides)
    return VerdictFacts(**base)  # type: ignore[arg-type]


def request(values: dict[str, float] | None = None, goal: str = "portfolio", **kwargs: object) -> VerdictRequest:
    return VerdictRequest(
        idea_id="idea_5", version=1, run_id="run_90",
        profile=kwargs.pop("profile", profile(goal)),  # type: ignore[arg-type]
        scores=kwargs.pop("scores", scores(values or EXAMPLE)),  # type: ignore[arg-type]
        facts=kwargs.pop("facts", facts()),  # type: ignore[arg-type]
        adjustments=kwargs.pop("adjustments", []),  # type: ignore[arg-type]
    )


def flat(value: float) -> dict[str, float]:
    return {d: value for d in DIMENSIONS}


# --------------------------------------------------------------------------- rules file


def test_every_weight_preset_adds_to_100() -> None:
    for goal, row in RULES.weights.items():
        assert sum(row.values()) == pytest.approx(100), goal
        assert set(row) == set(DIMENSIONS)


def test_starting_values_match_the_description() -> None:
    assert (RULES.t_go, RULES.t_no, RULES.floor, RULES.confidence_min) == (70, 50, 1.5, 0.5)
    assert RULES.weights["startup"] == {"demand_pain": 25, "competition": 20, "differentiation": 20, "feasibility": 15, "risk": 15, "learning": 5}
    assert RULES.weights["course_project"]["feasibility"] == 35


def test_rules_that_do_not_add_to_100_are_rejected() -> None:
    import yaml
    from iv_verdict.config import default_path

    raw = yaml.safe_load(default_path().read_text(encoding="utf-8"))
    raw["weights"]["startup"]["risk"] = 20
    with pytest.raises(RulesError):
        parse_rules(raw)


# --------------------------------------------------------------------------- worked example (description 5.4)


def test_worked_example_base_score_is_70_5_and_go() -> None:
    verdict = decide(request(), RULES)
    assert verdict.score == 70.5
    assert verdict.verdict == "GO"
    assert all(state == "pass" for state in verdict.gates.values())
    assert verdict.weakest_dimension == "competition"
    assert verdict.weights == RULES.weights["portfolio"]


def test_worked_example_feasibility_weight_minus_20_percent_flips_to_pivot() -> None:
    moved = shift_weight(RULES.weights["portfolio"], "feasibility", -0.2)
    assert moved["feasibility"] == pytest.approx(20)
    assert sum(moved.values()) == pytest.approx(100)
    assert weighted_score(EXAMPLE, moved) == pytest.approx(69.8667, abs=1e-3)
    verdict = decide(request(), RULES)
    assert verdict.stability == "BORDERLINE"
    flip = next(f for f in verdict.sensitivity.flips if f.change == "feasibility weight -20%")
    assert flip.verdict == "PIVOT" and flip.score == pytest.approx(69.87)


def test_sensitivity_always_makes_14_runs() -> None:
    assert decide(request(), RULES).sensitivity.runs == 14


def test_worked_example_what_if_competition_3_is_a_stable_go() -> None:
    base = request()
    verdict = decide(apply_change(base, WhatIfChange(dimension="competition", new_score=3.0)), RULES)
    assert verdict.version == 2
    assert verdict.score == 73.5
    assert (verdict.verdict, verdict.stability) == ("GO", "STABLE")
    moved = shift_weight(RULES.weights["portfolio"], "feasibility", -0.2)
    assert weighted_score({**EXAMPLE, "competition": 3.0}, moved) == pytest.approx(73.0667, abs=1e-3)


def test_what_would_make_go_finds_the_competition_change() -> None:
    options = decide(request(), RULES).what_would_make_go
    first = options[0]
    assert (first.dimension, first.from_score, first.to_score) == ("competition", 2.0, 3.0)
    assert (first.new_score, first.new_verdict, first.new_stability) == (73.5, "GO", "STABLE")
    assert "narrow" in first.change


# --------------------------------------------------------------------------- gates


@pytest.mark.parametrize(
    ("sources", "platforms", "expected"),
    [(2, 2, "INSUFFICIENT_EVIDENCE"), (3, 1, "INSUFFICIENT_EVIDENCE"), (0, 0, "INSUFFICIENT_EVIDENCE"), (3, 2, "GO")],
)
def test_evidence_gate(sources: int, platforms: int, expected: str) -> None:
    verdict = decide(request(flat(4.0), facts=facts(n_sources=sources, n_platforms=platforms)), RULES)
    assert verdict.verdict == expected
    if expected == "INSUFFICIENT_EVIDENCE":
        assert verdict.gates["evidence"] == "fail"
        assert verdict.gates["feasibility"] == "not_checked"
        assert verdict.score is None and verdict.missing
        assert verdict.what_would_make_go[0].kind == "evidence"


def test_evidence_gate_says_what_is_missing() -> None:
    verdict = decide(request(flat(4.0), facts=facts(n_sources=1, n_platforms=1)), RULES)
    assert "1 independent source(s) found, 3 needed" in verdict.gate_details["evidence"]
    assert "1 platform(s) found, 2 needed" in verdict.gate_details["evidence"]


def test_abstained_scorer_gives_insufficient_evidence_and_names_the_dimension() -> None:
    items = scores(flat(4.0))
    items[0] = DimensionScore(dimension="demand_pain", abstained=True)
    verdict = decide(request(scores=items), RULES)
    assert verdict.verdict == "INSUFFICIENT_EVIDENCE"
    assert "demand_pain" in verdict.gate_details["evidence"]


def test_missing_dimension_gives_insufficient_evidence() -> None:
    verdict = decide(request(scores=scores(flat(4.0))[:5]), RULES)
    assert verdict.verdict == "INSUFFICIENT_EVIDENCE"
    assert "learning" in verdict.missing[0]


def test_feasibility_gate_states_the_hours_gap() -> None:
    solo = profile(hours=5, weeks=4, team=1)  # 20 hours
    verdict = decide(request(flat(4.5), profile=solo, facts=facts(effort_hours=200)), RULES)
    assert verdict.verdict == "NO-GO"
    assert verdict.gates == {"evidence": "pass", "feasibility": "fail", "risk": "not_checked", "duplicate": "not_checked"}
    assert "180 h short" in verdict.gate_details["feasibility"]
    kinds = {o.kind for o in verdict.what_would_make_go}
    assert kinds == {"hours"} and len(verdict.what_would_make_go) == 2


def test_feasibility_gate_passes_when_effort_equals_hours() -> None:
    exact = profile(hours=10, weeks=10, team=1)  # 100 hours
    assert decide(request(flat(4.0), profile=exact, facts=facts(effort_hours=100)), RULES).gates["feasibility"] == "pass"


def test_passed_feasibility_gate_states_the_hours() -> None:
    team = profile(hours=30, weeks=12, team=3)  # 1080 hours
    verdict = decide(request(flat(4.0), profile=team, facts=facts(effort_hours=175)), RULES)
    assert verdict.gates["feasibility"] == "pass"
    assert verdict.gate_details["feasibility"] == "about 175 h of work, 1080 h available"


def test_same_idea_different_students() -> None:
    """A large idea is GO for a team with 200 free hours and NO-GO for a solo student with 20."""
    big = facts(effort_hours=180)
    team = profile(hours=10, weeks=10, team=2)
    solo = profile(hours=2, weeks=10, team=1)
    assert decide(request(flat(4.0), profile=team, facts=big), RULES).verdict == "GO"
    assert decide(request(flat(4.0), profile=solo, facts=big), RULES).verdict == "NO-GO"


def test_missing_effort_estimate_is_not_guessed() -> None:
    verdict = decide(request(flat(4.0), facts=facts(effort_hours=None)), RULES)
    assert verdict.verdict == "INSUFFICIENT_EVIDENCE"
    assert verdict.missing == ["build effort estimate"]


def test_risk_gate_names_the_blocker() -> None:
    verdict = decide(request(flat(4.5), facts=facts(risk_blockers=["stores medical records without consent"])), RULES)
    assert verdict.verdict == "NO-GO"
    assert verdict.gates["risk"] == "fail" and verdict.gates["duplicate"] == "not_checked"
    assert "medical records" in verdict.gate_details["risk"]
    assert verdict.what_would_make_go[0].kind == "risk"


def test_duplicate_gate_names_the_product() -> None:
    clone = facts(duplicates=[DuplicateHit(name="ExampleApp", url="https://example.com", card_id="card_1")])
    verdict = decide(request({**flat(4.5), "differentiation": 2.5}, facts=clone), RULES)
    assert verdict.verdict == "NO-GO"
    assert verdict.gates["duplicate"] == "fail"
    assert "ExampleApp" in verdict.gate_details["duplicate"]
    option = verdict.what_would_make_go[0]
    assert (option.kind, option.to_score) == ("duplicate", 3.0)


def test_duplicate_is_tolerated_when_differentiation_is_3_or_more() -> None:
    clone = facts(duplicates=[DuplicateHit(name="ExampleApp")])
    verdict = decide(request({**flat(4.5), "differentiation": 3.0}, facts=clone), RULES)
    assert verdict.gates["duplicate"] == "pass" and verdict.verdict == "GO"


def test_gates_are_checked_in_order() -> None:
    everything_wrong = facts(n_sources=1, n_platforms=1, effort_hours=9999, risk_blockers=["x"], duplicates=[DuplicateHit(name="y")])
    assert decide(request(flat(1.0), facts=everything_wrong), RULES).verdict == "INSUFFICIENT_EVIDENCE"
    feasibility_first = facts(effort_hours=9999, risk_blockers=["x"])
    verdict = decide(request(flat(4.0), facts=feasibility_first), RULES)
    assert verdict.gates["feasibility"] == "fail" and verdict.gates["risk"] == "not_checked"


# --------------------------------------------------------------------------- thresholds and floor


@pytest.mark.parametrize(
    ("value", "score", "expected"),
    [(3.5, 70.0, "GO"), (3.45, 69.0, "PIVOT"), (2.5, 50.0, "PIVOT"), (2.45, 49.0, "NO-GO"), (5.0, 100.0, "GO"), (0.0, 0.0, "NO-GO")],
)
def test_threshold_edges(value: float, score: float, expected: str) -> None:
    verdict = decide(request(flat(value), goal="course_project"), RULES)
    assert verdict.score == pytest.approx(score)
    assert verdict.verdict == expected


def test_floor_breach_gives_pivot_and_names_the_breached_dimension() -> None:
    values = {**flat(5.0), "risk": 1.0}
    verdict = decide(request(values), RULES)
    assert verdict.score == 92.0
    assert verdict.verdict == "PIVOT"
    assert verdict.weakest_dimension == "risk"


def test_score_exactly_on_the_floor_is_not_a_breach() -> None:
    assert decide(request({**flat(5.0), "risk": 1.5}), RULES).verdict == "GO"


def test_floor_does_not_apply_to_learning() -> None:
    assert decide(request({**flat(5.0), "learning": 0.0}, goal="startup"), RULES).verdict == "GO"


def test_floor_breach_below_t_no_is_no_go() -> None:
    assert decide(request({**flat(2.0), "risk": 0.0}), RULES).verdict == "NO-GO"


def test_weights_depend_on_the_goal() -> None:
    values = {"demand_pain": 5, "competition": 5, "differentiation": 5, "feasibility": 2, "risk": 5, "learning": 2}
    assert decide(request(values, goal="startup"), RULES).score == 88.0
    assert decide(request(values, goal="course_project"), RULES).score == 67.0


# --------------------------------------------------------------------------- confidence


def test_confidence_formula() -> None:
    verdict = decide(request(flat(4.0), scores=scores(flat(4.0), conf=0.7), facts=facts(n_sources=4)), RULES)
    assert verdict.confidence == pytest.approx(0.7 * 0.7 + 0.3 * 0.8)


def test_low_confidence_abstains() -> None:
    verdict = decide(request(scores=scores(flat(4.5), conf=0.3), facts=facts(n_sources=3)), RULES)
    assert verdict.confidence == pytest.approx(0.39)
    assert verdict.verdict == "INSUFFICIENT_EVIDENCE"
    assert verdict.score == 90.0  # the score was computed, the engine still abstains
    assert "confidence" in verdict.missing[0]


def test_confidence_exactly_at_the_minimum_passes() -> None:
    # 0.7 x 0.5 + 0.3 x (3 / 5) = 0.53; pick the mean so the total is exactly 0.5.
    conf = (0.5 - 0.3 * 0.6) / 0.7
    verdict = decide(request(scores=scores(flat(4.5), conf=conf), facts=facts(n_sources=3)), RULES)
    assert verdict.verdict == "GO"


# --------------------------------------------------------------------------- sensitivity


def test_stable_when_no_run_flips() -> None:
    verdict = decide(request(flat(4.5)), RULES)
    assert (verdict.verdict, verdict.stability, verdict.sensitivity.flipped) == ("GO", "STABLE", 0)
    assert verdict.what_would_make_go == []


def test_least_confident_score_is_the_one_that_moves() -> None:
    confs = {"risk": 0.2}
    verdict = decide(request(flat(3.5), goal="startup", scores=scores(flat(3.5), confs=confs)), RULES)
    flip = verdict.sensitivity.flips[0]
    assert flip.change == "risk score -1" and flip.verdict == "PIVOT"
    assert verdict.stability == "BORDERLINE"


def test_shift_weight_keeps_the_total_and_the_proportions() -> None:
    weights = RULES.weights["startup"]
    for dim in DIMENSIONS:
        for factor in (0.2, -0.2):
            moved = shift_weight(weights, dim, factor)
            assert sum(moved.values()) == pytest.approx(100)
            assert moved[dim] == pytest.approx(weights[dim] * (1 + factor))
    moved = shift_weight(weights, "demand_pain", -0.2)
    assert moved["competition"] / moved["risk"] == pytest.approx(weights["competition"] / weights["risk"])


def test_no_go_can_also_be_borderline() -> None:
    verdict = decide(request(flat(2.45), goal="course_project"), RULES)
    assert verdict.verdict == "NO-GO" and verdict.stability == "BORDERLINE"


# --------------------------------------------------------------------------- challenge


def test_one_accepted_objection_lowers_score_and_confidence() -> None:
    verdict = decide(request(adjustments=[ChallengeAdjustment(dimension="demand_pain", accepted_objections=1)]), RULES)
    demand = next(s for s in verdict.scores if s.dimension == "demand_pain")
    assert demand.score == 3.0 and demand.confidence == pytest.approx(0.7)
    assert verdict.score == 69.0 and verdict.verdict == "PIVOT"


def test_challenge_is_capped_at_one_point() -> None:
    adjustments = [ChallengeAdjustment(dimension="demand_pain", accepted_objections=2),
                   ChallengeAdjustment(dimension="demand_pain", accepted_objections=3)]
    demand = next(s for s in decide(request(adjustments=adjustments), RULES).scores if s.dimension == "demand_pain")
    assert demand.score == 2.5 and demand.confidence == pytest.approx(0.6)


def test_rejected_objections_change_nothing() -> None:
    plain = decide(request(), RULES)
    challenged = decide(request(adjustments=[ChallengeAdjustment(dimension="risk", accepted_objections=0)]), RULES)
    assert challenged.model_dump() == plain.model_dump()


# --------------------------------------------------------------------------- what-if


def test_what_if_more_hours_passes_the_feasibility_gate() -> None:
    base = request(flat(4.5), profile=profile(hours=5, weeks=4, team=1), facts=facts(effort_hours=100))
    assert decide(base, RULES).verdict == "NO-GO"
    changed = decide(apply_change(base, WhatIfChange(hours_per_week=25)), RULES)
    assert changed.verdict == "GO" and changed.version == 2


def test_what_if_smaller_scope_passes_the_feasibility_gate() -> None:
    base = request(flat(4.5), profile=profile(hours=5, weeks=4, team=1), facts=facts(effort_hours=100))
    assert decide(apply_change(base, WhatIfChange(effort_hours=20)), RULES).verdict == "GO"


def test_pivot_gets_options_that_really_reach_go() -> None:
    base = request(flat(3.0), goal="course_project")
    verdict = decide(base, RULES)
    assert verdict.verdict == "PIVOT" and verdict.what_would_make_go
    for option in verdict.what_would_make_go:
        applied = decide(apply_change(base, WhatIfChange(dimension=option.dimension, new_score=option.to_score)), RULES)  # type: ignore[arg-type]
        assert applied.verdict == option.new_verdict == "GO"
        assert applied.score == option.new_score


def test_several_dimensions_are_raised_when_one_is_not_enough() -> None:
    verdict = decide(request(flat(1.0), goal="course_project"), RULES)
    assert verdict.verdict == "NO-GO"
    option = verdict.what_would_make_go[0]
    assert option.dimension is None and " and " in option.change and option.new_verdict == "GO"


# --------------------------------------------------------------------------- determinism and shape


def test_same_input_gives_same_output() -> None:
    first = decide(request(), RULES).model_dump_json()
    for _ in range(5):
        assert decide(request(), RULES).model_dump_json() == first


def test_score_order_in_the_request_does_not_matter() -> None:
    forward = decide(request(), RULES)
    backward = decide(request(scores=list(reversed(scores(EXAMPLE)))), RULES)
    assert forward.model_dump() == backward.model_dump()


def test_verdict_records_versions_and_thresholds() -> None:
    verdict = decide(request(), RULES, rubrics_version="r5")
    assert verdict.versions == {"engine": "m11@v2", "rubrics": "r5", "profile_weights": "w1"}
    assert verdict.thresholds == {"T_go": 70, "T_no": 50, "floor": 1.5}
    assert [s.dimension for s in verdict.scores] == list(DIMENSIONS)


def test_score_stage_duplicate_recheck_in_sensitivity() -> None:
    values = {**flat(4.5), "differentiation": 3.5}
    assert score_stage(values, RULES.weights["startup"], True, RULES).label == "GO"
    assert score_stage({**values, "differentiation": 2.5}, RULES.weights["startup"], True, RULES).label == "NO-GO"


def test_reasons_name_the_lines_and_dimensions_in_plain_words() -> None:
    go = decide(request(), RULES)
    assert "Weighted score 70.5 of 100 using the portfolio weights." in go.reasons
    assert "Score is at or above the GO line (70) and no score is below the floor (1.5)." in go.reasons

    pivot = decide(request({**EXAMPLE, "learning": 1.0, "competition": 2.0, "demand_pain": 3.0}, goal="course_project"), RULES)
    assert pivot.verdict == "PIVOT"
    assert any(reason.startswith("Score is between the NO-GO line (50) and the GO line (70).") for reason in pivot.reasons)
    assert any("using the course project weights" in reason for reason in pivot.reasons)
    assert not any("T_go" in reason or "T_no" in reason or "_" in reason.split("Weakest dimension:")[-1] for reason in pivot.reasons)
