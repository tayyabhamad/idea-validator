"""The numbers of the comparison table. Each function takes plain lists, one entry per test row.

A row where the model gave no valid answer has `None` as its predicted score. Such rows count
against the valid-JSON rate; MAE and within-1 are taken over the rows that do have a score, so
the three numbers are read together.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence


def _pairs(predicted: Sequence[float | None], human: Sequence[float]) -> list[tuple[float, float]]:
    if len(predicted) != len(human):
        raise ValueError("predicted and human scores must have the same length")
    return [(float(p), float(h)) for p, h in zip(predicted, human, strict=True) if p is not None]


def mae(predicted: Sequence[float | None], human: Sequence[float]) -> float | None:
    """Mean absolute error against the human scores, over the rows with a valid prediction."""
    pairs = _pairs(predicted, human)
    return sum(abs(p - h) for p, h in pairs) / len(pairs) if pairs else None


def within_one(predicted: Sequence[float | None], human: Sequence[float]) -> float | None:
    """Share of valid predictions at most one point away from the human score."""
    pairs = _pairs(predicted, human)
    return sum(1 for p, h in pairs if abs(p - h) <= 1.0 + 1e-9) / len(pairs) if pairs else None


def valid_json_rate(valid: Sequence[bool]) -> float | None:
    """Share of replies that were valid JSON in the answer format."""
    return sum(1 for flag in valid if flag) / len(valid) if valid else None


def real_evidence_share(cited: Sequence[Sequence[str]], shown: Sequence[Sequence[str]]) -> float | None:
    """Of all evidence ids the model cited, the share that were in the prompt it was given."""
    if len(cited) != len(shown):
        raise ValueError("cited and shown must have the same length")
    total = real = 0
    for cited_ids, shown_ids in zip(cited, shown, strict=True):
        allowed = set(shown_ids)
        total += len(cited_ids)
        real += sum(1 for evidence_id in cited_ids if evidence_id in allowed)
    return real / total if total else None


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def median(values: Sequence[float]) -> float | None:
    return float(statistics.median(values)) if values else None
