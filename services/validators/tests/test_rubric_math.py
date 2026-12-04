"""The feature-derived score, the blend and the rounding, as the rubric files define them."""

from __future__ import annotations

import pytest
from iv_validators.base import evidence_factor
from iv_validators.rubrics import blend, feature_score, interpolate, load_rubric, round_half, rubric_id

from ivcommon.schemas import DIMENSIONS


@pytest.mark.parametrize(
    ("value", "expected"),
    [(2.24, 2.0), (2.25, 2.5), (2.74, 2.5), (2.75, 3.0), (3.4, 3.5), (4.14, 4.0), (0.2, 0.0), (5.3, 5.0), (-1.0, 0.0), (3.0, 3.0)],
)
def test_round_to_the_nearest_half(value: float, expected: float) -> None:
    assert round_half(value) == expected


def test_blend_uses_the_weights_in_the_rubric_file() -> None:
    demand, feasibility = load_rubric("demand_pain"), load_rubric("feasibility")
    assert demand["blend"] == {"model": 0.6, "features": 0.4}
    assert blend(demand, 4.0, 2.5) == 3.5  # 0.6 x 4 + 0.4 x 2.5 = 3.4
    assert blend(demand, 2.0, 4.35) == 3.0  # 1.2 + 1.74 = 2.94
    assert feasibility["blend"] == {"model": 0.4, "features": 0.6}
    assert blend(feasibility, 4.0, 2.5) == 3.0  # 0.4 x 4 + 0.6 x 2.5 = 3.1
    assert blend(feasibility, 5.0, 0.0) == 2.0
    # Without a feature score the model's judgment stands alone, still on the half-point grid.
    assert blend(demand, 3.3, None) == 3.5


def test_interpolate_draws_straight_lines_and_holds_the_end_values() -> None:
    points = [[0, 0.0], [2, 0.4], [5, 0.8], [8, 1.0]]
    assert interpolate(points, -3) == 0.0
    assert interpolate(points, 1) == pytest.approx(0.2)
    assert interpolate(points, 2) == pytest.approx(0.4)
    assert interpolate(points, 6.5) == pytest.approx(0.9)
    assert interpolate(points, 40) == 1.0
    assert interpolate([[0.2, 1.0], [0.5, 0.5], [0.8, 0.0]], 0.65) == pytest.approx(0.25)  # falling line


def test_feature_score_for_demand() -> None:
    rubric = load_rubric("demand_pain")
    features = {"n_cards": 5, "n_platforms": 2, "n_complaints": 3, "trend_growth": 0.2, "trend_score": 1.0}
    # 5 x (0.30 x 0.8 + 0.25 x 0.7 + 0.30 x 0.7 + 0.15 x 1.0) = 3.875
    assert feature_score(rubric, features) == pytest.approx(3.875, abs=0.006)
    # A feature that could not be computed is left out and the other weights are rescaled.
    assert feature_score(rubric, {**features, "trend_score": None}) == pytest.approx(5 * 0.625 / 0.85, abs=0.006)
    assert feature_score(rubric, {"n_cards": 0, "n_platforms": 0, "n_complaints": 0, "trend_score": 0}) == 0.0
    assert feature_score(rubric, {}) is None


def test_caps_limit_the_feature_score() -> None:
    risk = load_rubric("risk")
    clean = {"n_blockers": 0, "n_concerns": 0, "platform_dependency": 0, "private_data": 0}
    assert feature_score(risk, clean) == 5.0
    assert feature_score(risk, {**clean, "n_blockers": 1}) == 0.5

    competition = load_rubric("competition")
    alone = {"n_competitors": 0, "n_strong_competitors": 0, "max_similarity": 0.1, "n_duplicates": 0}
    assert feature_score(competition, alone) == 5.0
    assert feature_score(competition, {**alone, "n_duplicates": 1}) == 1.5

    feasibility = load_rubric("feasibility")
    fits = {"hours_margin_ratio": 0.6, "skill_coverage": 1.0, "compute_fit": 1}
    assert feature_score(feasibility, fits) == 5.0
    assert feature_score(feasibility, {**fits, "compute_fit": 0}) == 2.5
    assert feature_score(feasibility, {**fits, "hours_margin_ratio": -0.1}) <= 2.0


@pytest.mark.parametrize("dimension", DIMENSIONS)
def test_every_rubric_loads_with_weights_that_add_to_one(dimension: str) -> None:
    rubric = load_rubric(dimension)
    assert rubric_id(rubric) == f"{dimension}@v1"
    assert rubric["blend"]["model"] + rubric["blend"]["features"] == pytest.approx(1.0)
    assert sum(term["weight"] for term in rubric["feature_score"]["terms"]) == pytest.approx(1.0)
    # The best and the worst feature values stay inside the scale.
    best = {term["feature"]: max(term["points"], key=lambda p: p[1])[0] for term in rubric["feature_score"]["terms"]}
    worst = {term["feature"]: min(term["points"], key=lambda p: p[1])[0] for term in rubric["feature_score"]["terms"]}
    assert feature_score(rubric, best) == 5.0
    assert 0.0 <= feature_score(rubric, worst) <= 1.0


def test_confidence_factor_falls_when_evidence_is_thin() -> None:
    config = {"full_cards": 4, "min_factor": 0.5}
    assert [evidence_factor(n, config) for n in (0, 1, 2, 3, 4, 9)] == [0.5, 0.5, 0.5, 0.75, 1.0, 1.0]
