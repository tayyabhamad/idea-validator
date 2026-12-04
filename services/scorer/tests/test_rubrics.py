"""Every rubric file has the format the course guide asks for (Guide 10)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from iv_scorer.rubrics import OUTPUT_FIELDS, RubricError, load_all, load_rubric, parse_rubric, rubric_id, rubric_path

from ivcommon.schemas import DIMENSIONS


def raw(dimension: str) -> dict[str, Any]:
    return yaml.safe_load(rubric_path(dimension).read_text(encoding="utf-8"))


def test_there_is_one_rubric_file_per_dimension() -> None:
    directory = rubric_path("demand_pain").parent
    assert sorted(path.name for path in Path(directory).glob("*@v1.yaml")) == sorted(f"{d}@v1.yaml" for d in DIMENSIONS)
    assert {d: rubric_id(r) for d, r in load_all().items()} == {d: f"{d}@v1" for d in DIMENSIONS}


@pytest.mark.parametrize("dimension", DIMENSIONS)
def test_rubric_has_an_anchor_for_every_score(dimension: str) -> None:
    rubric = raw(dimension)
    assert rubric["dimension"] == dimension and rubric["version"] == 1 and rubric["scale"] == "0-5"
    assert sorted(rubric["anchors"]) == [0, 1, 2, 3, 4, 5]
    assert all(isinstance(text, str) and len(text) > 20 for text in rubric["anchors"].values())
    assert set(rubric["output_schema"]) == set(OUTPUT_FIELDS)
    assert rubric["features"] and all(isinstance(name, str) for name in rubric["features"])


@pytest.mark.parametrize("dimension", DIMENSIONS)
def test_rubric_has_a_worked_example_for_every_level(dimension: str) -> None:
    rubric = raw(dimension)
    assert {example["level"] for example in rubric["examples"]} == {0, 1, 2, 3, 4, 5}
    for example in rubric["examples"]:
        output, supplied = example["output"], {item["evidence_id"] for item in example["evidence"]}
        assert example["idea"] and all(item["quote"] for item in example["evidence"])
        assert set(output) == set(OUTPUT_FIELDS)
        assert output["score"] == example["level"]
        assert 0 <= output["confidence"] <= 1
        assert output["evidence_ids"] and set(output["evidence_ids"]) <= supplied
        assert output["reason"]
        assert set(example["features"]) <= set(rubric["features"])


@pytest.mark.parametrize("dimension", DIMENSIONS)
def test_blend_weights_add_to_one_and_feature_score_is_documented(dimension: str) -> None:
    rubric = raw(dimension)
    blend = rubric["blend"]
    assert set(blend) == {"model", "features"}
    assert blend["model"] + blend["features"] == pytest.approx(1.0)
    assert 0 < blend["model"] < 1
    terms = rubric["feature_score"]["terms"]
    assert rubric["feature_score"]["formula"]
    assert sum(term["weight"] for term in terms) == pytest.approx(1.0)
    for term in terms:
        assert term["feature"] in rubric["features"]
        xs = [x for x, _ in term["points"]]
        assert xs == sorted(xs) and all(0 <= y <= 1 for _, y in term["points"])
    for cap in rubric["feature_score"].get("caps") or []:
        assert cap["feature"] in rubric["features"] and 0 <= cap["max_score"] <= 5
        assert ("above" in cap) != ("below" in cap)


def test_a_rubric_missing_an_anchor_an_example_or_with_bad_blend_is_rejected() -> None:
    good = raw("risk")
    assert parse_rubric(copy.deepcopy(good), "risk", 1)["anchors"][5]

    no_anchor = copy.deepcopy(good)
    del no_anchor["anchors"][3]
    no_example = copy.deepcopy(good)
    no_example["examples"] = [e for e in no_example["examples"] if e["level"] != 4]
    bad_blend = copy.deepcopy(good)
    bad_blend["blend"] = {"model": 0.7, "features": 0.4}
    for broken in (no_anchor, no_example, bad_blend):
        with pytest.raises(RubricError):
            parse_rubric(broken, "risk", 1)
    with pytest.raises(RubricError):
        parse_rubric(copy.deepcopy(good), "learning", 1)
    with pytest.raises(RubricError):
        load_rubric("risk", 99)
