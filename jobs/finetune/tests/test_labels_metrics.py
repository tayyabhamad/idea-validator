"""Draft validation, the answer format and the metric functions."""

from __future__ import annotations

import json

import pytest
from iv_finetune.labels import ANSWER_KEYS, answer_schema, canonical_answer, parse_answer, validate_draft
from iv_finetune.metrics import mae, mean, median, real_evidence_share, valid_json_rate, within_one

SHOWN = ["card_a#c0", "card_b#c1"]


def reply(**overrides: object) -> str:
    answer: dict[str, object] = {"score": 3, "confidence": 0.7, "evidence_ids": ["card_a#c0"], "reason": "Two sources agree."}
    answer.update(overrides)
    return json.dumps(answer)


# --------------------------------------------------------------------------- draft validation


def test_valid_draft_is_accepted() -> None:
    label, problems = validate_draft(reply(), SHOWN)
    assert problems == []
    assert label == {"score": 3, "confidence": 0.7, "evidence_ids": ["card_a#c0"], "reason": "Two sources agree."}


def test_draft_with_unknown_evidence_id_is_rejected() -> None:
    label, problems = validate_draft(reply(evidence_ids=["card_a#c0", "card_zzz#c4"]), SHOWN)
    assert label is None
    assert any("card_zzz#c4" in problem for problem in problems)


def test_draft_without_evidence_is_rejected() -> None:
    label, problems = validate_draft(reply(evidence_ids=[]), SHOWN)
    assert label is None and problems == ["no evidence id cited"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("the idea is good", "not valid JSON"),
        ("[1, 2]", "not a JSON object"),
        (reply(score=6), "score must be a number from 0 to 5"),
        (reply(score=-1), "score must be a number from 0 to 5"),
        (reply(score=True), "score must be a number from 0 to 5"),
        (reply(score=2.5), "score must be a whole level from 0 to 5"),
        (reply(confidence=1.4), "confidence must be a number from 0 to 1"),
        (reply(evidence_ids="card_a#c0"), "evidence_ids must be a list of strings"),
        (reply(reason=""), "reason is empty"),
        (reply(verdict="GO"), "unexpected keys: verdict"),
        (json.dumps({"score": 3, "confidence": 0.5, "evidence_ids": ["card_a#c0"]}), "reason must be a string"),
    ],
)
def test_bad_drafts_are_rejected_with_a_reason(text: str, expected: str) -> None:
    label, problems = validate_draft(text, SHOWN)
    assert label is None
    assert expected in problems


def test_score_given_as_whole_float_becomes_an_integer_level() -> None:
    label, _ = validate_draft(reply(score=4.0), SHOWN)
    assert label is not None and label["score"] == 4 and isinstance(label["score"], int)


def test_code_fence_is_tolerated_like_the_scorer_service_does() -> None:
    answer, problems = parse_answer("```json\n" + reply() + "\n```")
    assert answer is not None and problems == []


def test_parse_answer_accepts_half_points_but_draft_validation_does_not() -> None:
    answer, _ = parse_answer(reply(score=3.5))
    assert answer is not None and answer["score"] == 3.5
    assert validate_draft(reply(score=3.5), SHOWN)[0] is None


def test_canonical_answer_is_compact_json_with_fixed_key_order() -> None:
    text = canonical_answer({"reason": "Because.", "evidence_ids": ["card_a#c0"], "confidence": 0.7049, "score": 2})
    assert text == '{"score":2,"confidence":0.7,"evidence_ids":["card_a#c0"],"reason":"Because."}'
    assert tuple(json.loads(text)) == ANSWER_KEYS


def test_answer_schema_is_closed_and_asks_for_whole_levels_when_drafting() -> None:
    schema = answer_schema(integer_score=True)
    assert schema["properties"]["score"] == {"type": "integer"}
    assert schema["required"] == list(ANSWER_KEYS) and schema["additionalProperties"] is False
    assert answer_schema(integer_score=False)["properties"]["score"] == {"type": "number"}


# --------------------------------------------------------------------------- metrics


def test_mae_ignores_rows_without_a_valid_prediction() -> None:
    assert mae([3, None, 5, 0], [4, 2, 5, 2]) == pytest.approx((1 + 0 + 2) / 3)
    assert mae([None, None], [1, 2]) is None
    assert mae([], []) is None


def test_within_one_counts_exactly_one_point_as_within() -> None:
    assert within_one([3, 1, 5, None], [4, 3, 5, 0]) == pytest.approx(2 / 3)
    assert within_one([2.5], [3.5]) == 1.0
    assert within_one([None], [3]) is None


def test_metrics_reject_lists_of_different_length() -> None:
    with pytest.raises(ValueError):
        mae([1, 2], [1])
    with pytest.raises(ValueError):
        real_evidence_share([["a"]], [])


def test_valid_json_rate() -> None:
    assert valid_json_rate([True, False, True, True]) == 0.75
    assert valid_json_rate([]) is None


def test_real_evidence_share_counts_ids_not_rows() -> None:
    cited = [["a#c0", "b#c0"], ["zzz#c1"], []]
    shown = [["a#c0", "b#c0", "c#c0"], ["a#c0"], ["a#c0"]]
    assert real_evidence_share(cited, shown) == pytest.approx(2 / 3)
    assert real_evidence_share([[], []], [["a#c0"], []]) is None


def test_mean_and_median() -> None:
    assert mean([1.0, 2.0, 6.0]) == 3.0 and median([1.0, 2.0, 6.0]) == 2.0
    assert mean([]) is None and median([]) is None
