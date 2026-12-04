"""Verdict-quality numbers: agreement, the confusion matrix, false GO, and the baseline check.

Pure functions over (human verdict, system verdict) pairs, so they are tested without a system.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from statistics import mean, median
from typing import Any

LABELS: tuple[str, ...] = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
ERROR = "ERROR"  # the run failed or returned no verdict: counted as a disagreement, never dropped
SYSTEM_LABELS: tuple[str, ...] = (*LABELS, ERROR)

_ALIASES = {
    "GO": "GO", "PIVOT": "PIVOT", "NOGO": "NO-GO", "NO-GO": "NO-GO", "NO_GO": "NO-GO", "NO GO": "NO-GO",
    "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE", "INSUFFICIENT EVIDENCE": "INSUFFICIENT_EVIDENCE",
    "INSUFFICIENT-EVIDENCE": "INSUFFICIENT_EVIDENCE", "INSUFFICIENT": "INSUFFICIENT_EVIDENCE",
}


def normalise(label: Any) -> str | None:
    """A verdict label as the system spells it, or None when the text is not a verdict."""
    return _ALIASES.get(" ".join(str(label or "").upper().split()))


def system_label(label: Any) -> str:
    return normalise(label) or ERROR


def confusion(pairs: Sequence[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """Rows are the human verdict, columns the system's. Every cell is present, zero or not."""
    matrix = {human: {system: 0 for system in SYSTEM_LABELS} for human in LABELS}
    for human, system in pairs:
        matrix[human][system if system in SYSTEM_LABELS else ERROR] += 1
    return matrix


def agreement(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Share of ideas where the system's verdict is the human one. None for an empty set."""
    if not pairs:
        return None
    return sum(1 for human, system in pairs if human == system) / len(pairs)


def false_go(pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """The costly mistake, counted on its own: the system said GO and the labellers did not.
    The rate is taken over the ideas the labellers did not call GO. `on_human_no_go` is the worst
    part of it: GO for an idea the labellers called NO-GO."""
    not_go = [(human, system) for human, system in pairs if human != "GO"]
    count = sum(1 for _, system in not_go if system == "GO")
    return {
        "count": count,
        "n_human_not_go": len(not_go),
        "rate": count / len(not_go) if not_go else None,
        "on_human_no_go": sum(1 for human, system in not_go if human == "NO-GO" and system == "GO"),
    }


def per_category(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Agreement per labelled category (clear_go, clear_no_go, borderline, thin_evidence)."""
    grouped: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("category") or "uncategorised"), []).append((row["human_verdict"], row["system_verdict"]))
    return {
        category: {"n": len(pairs), "agree": sum(1 for human, system in pairs if human == system), "agreement": agreement(pairs)}
        for category, pairs in sorted(grouped.items())
    }


def spread(values: Sequence[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "median": None, "total": 0.0}
    return {"mean": mean(values), "median": median(values), "total": float(sum(values))}


def format_confusion(matrix: Mapping[str, Mapping[str, int]]) -> str:
    short = {"INSUFFICIENT_EVIDENCE": "INSUFF."}
    width = 9
    lines = [f"{'human / system':<24}" + "".join(f"{short.get(label, label):>{width}}" for label in SYSTEM_LABELS)]
    for human in LABELS:
        lines.append(f"{human:<24}" + "".join(f"{matrix[human][system]:>{width}}" for system in SYSTEM_LABELS))
    return "\n".join(lines)


# --------------------------------------------------------------------------- baseline

# metric name -> (tolerance key in config.yaml, direction, how the tolerance is applied)
RULES: dict[str, tuple[str, str, str]] = {
    "agreement": ("agreement_drop", "higher", "absolute"),
    "false_go_count": ("false_go_count_increase", "lower", "absolute"),
    "false_go_rate": ("false_go_rate_increase", "lower", "absolute"),
    "behaviour_pass_rate": ("behaviour_pass_rate_drop", "higher", "absolute"),
    "cost_per_verdict_usd": ("cost_per_verdict_increase_ratio", "lower", "ratio"),
    "latency_per_verdict_s": ("latency_per_verdict_increase_ratio", "lower", "ratio"),
}


def compare_with_baseline(
    current: Mapping[str, Any], baseline: Mapping[str, Any], tolerances: Mapping[str, Any]
) -> list[str]:
    """What got worse than the baseline by more than its tolerance. Empty means not worse.
    A metric the baseline has and the new result lacks counts as worse; a metric that is new is skipped."""
    worse: list[str] = []
    for name, (key, direction, kind) in RULES.items():
        old = baseline.get(name)
        if not isinstance(old, int | float) or isinstance(old, bool):
            continue
        new = current.get(name)
        if not isinstance(new, int | float) or isinstance(new, bool):
            worse.append(f"{name}: the baseline has {old:g}, this run has no value")
            continue
        tolerance = float(tolerances.get(key, 0.0))
        # a ratio of a baseline near zero allows nothing, so ratio metrics also get a fixed slack
        allowed = old * tolerance + float(tolerances.get(f"{name}_slack", 0.0)) if kind == "ratio" else tolerance
        if direction == "higher" and new < old - allowed - 1e-12:
            worse.append(f"{name}: {new:.4g} is below the baseline {old:.4g} by more than {allowed:.4g}")
        if direction == "lower" and new > old + allowed + 1e-12:
            worse.append(f"{name}: {new:.4g} is above the baseline {old:.4g} by more than {allowed:.4g}")
    return worse


def exit_code(regressions: Sequence[str]) -> int:
    """0 when the run is not worse than the baseline, 1 when it is."""
    return 1 if regressions else 0
