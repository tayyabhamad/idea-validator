"""The answer format: {"score", "confidence", "evidence_ids", "reason"}.

`parse_answer` decides whether a model reply is valid JSON in that format (what the scorer
service would accept before it looks at the evidence ids). `validate_draft` is stricter and is
applied to every hosted draft label before it may enter the dataset.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

ANSWER_KEYS: tuple[str, ...] = ("score", "confidence", "evidence_ids", "reason")
MAX_REASON_CHARS = 500


def answer_schema(integer_score: bool) -> dict[str, Any]:
    """JSON schema of the answer, shaped for strict structured output (closed object, no ranges).
    Draft labels ask for whole score levels; the evaluation asks for a number, as the service does."""
    return {
        "type": "object",
        "properties": {
            "score": {"type": "integer" if integer_score else "number"},
            "confidence": {"type": "number"},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"},
        },
        "required": list(ANSWER_KEYS),
        "additionalProperties": False,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def extract_json(text: str) -> Any:
    """Parse a reply as JSON. A Markdown code fence around it is removed, as the scorer service does."""
    body = text.strip()
    if body.startswith("```"):
        body = body.strip("`")
        body = body[body.find("{") :] if "{" in body else body
    return json.loads(body)


def parse_answer(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    """(answer, problems). The answer is None when the reply is not valid JSON in the answer format."""
    try:
        data = extract_json(text)
    except ValueError:
        return None, ["not valid JSON"]
    if not isinstance(data, dict):
        return None, ["not a JSON object"]
    problems: list[str] = []
    score = _number(data.get("score"))
    if score is None or not 0 <= score <= 5:
        problems.append("score must be a number from 0 to 5")
    confidence = _number(data.get("confidence"))
    if confidence is None or not 0 <= confidence <= 1:
        problems.append("confidence must be a number from 0 to 1")
    evidence_ids = data.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not all(isinstance(item, str) for item in evidence_ids):
        problems.append("evidence_ids must be a list of strings")
    reason = data.get("reason")
    if not isinstance(reason, str):
        problems.append("reason must be a string")
    if problems or score is None or confidence is None or not isinstance(evidence_ids, list):
        return None, problems
    answer = {
        "score": int(score) if score == int(score) else score,
        "confidence": confidence,
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "reason": " ".join(str(reason).split())[:MAX_REASON_CHARS],
    }
    extra = sorted(set(data) - set(ANSWER_KEYS))
    return answer, ([f"unexpected keys: {', '.join(extra)}"] if extra else [])


def evidence_problems(evidence_ids: Iterable[str], shown_ids: Iterable[str]) -> list[str]:
    shown = set(shown_ids)
    cited = list(evidence_ids)
    if not cited:
        return ["no evidence id cited"]
    unknown = [evidence_id for evidence_id in cited if evidence_id not in shown]
    return [f"evidence ids that were not shown: {', '.join(unknown[:5])}"] if unknown else []


def validate_draft(text: str, shown_ids: Iterable[str]) -> tuple[dict[str, Any] | None, list[str]]:
    """A draft label is accepted only when it is valid JSON, has a whole score level, a non-empty
    reason, no extra key, and cites at least one evidence id, all of them shown in the prompt."""
    answer, problems = parse_answer(text)
    if answer is None:
        return None, problems
    problems = list(problems)
    if not isinstance(answer["score"], int):
        problems.append("score must be a whole level from 0 to 5")
    if not answer["reason"]:
        problems.append("reason is empty")
    problems += evidence_problems(answer["evidence_ids"], shown_ids)
    return (None, problems) if problems else (answer, [])


def canonical_answer(label: Mapping[str, Any]) -> str:
    """The assistant message: compact JSON with a fixed key order and nothing else."""
    ordered = {
        "score": label["score"],
        "confidence": round(float(label["confidence"]), 2),
        "evidence_ids": list(label["evidence_ids"]),
        "reason": str(label["reason"]),
    }
    return json.dumps(ordered, ensure_ascii=False, separators=(",", ":"))
