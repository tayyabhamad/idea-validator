"""The numbers of `GET /summary`, `/metrics` and the dashboard, computed from the runs in the ledger."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from .ledger import CACHE_LAYERS, RunStats

VERDICT_ORDER = ("GO", "PIVOT", "NO-GO")


def percentile(values: Sequence[float], share: float) -> float:
    """Nearest-rank percentile: the smallest value with at least `share` of the values at or below it."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return float(ordered[max(0, math.ceil(share * len(ordered)) - 1)])


def rate(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def by_label(counts: dict[str, Any]) -> dict[str, Any]:
    """Verdict labels in their usual order, any other label after them."""
    known = [label for label in VERDICT_ORDER if label in counts]
    return {label: counts[label] for label in known + sorted(set(counts) - set(known))}


def verdict_counts(runs: Iterable[RunStats]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for stats in runs:
        counts.update(stats.verdicts)
    return by_label(dict(counts))


def _cost(runs: list[RunStats]) -> dict[str, Any]:
    """Cost per verdict. A run that ends with several verdicts (Discover) shares its cost equally among them."""
    spent: dict[str, float] = {}
    counts: Counter[str] = Counter()
    with_verdict = 0.0
    for stats in runs:
        if not stats.verdicts:
            continue
        with_verdict += stats.cost
        for label in stats.verdicts:
            counts[label] += 1
            spent[label] = spent.get(label, 0.0) + stats.cost / len(stats.verdicts)
    verdicts = sum(counts.values())
    return {
        "total_usd": round(sum(stats.cost for stats in runs), 6),
        "verdict_runs_usd": round(with_verdict, 6),
        "verdicts": verdicts,
        "per_verdict_usd": round(with_verdict / verdicts, 6) if verdicts else 0.0,
        "by_verdict": by_label({
            label: {"count": counts[label], "cost_usd": round(spent[label], 6),
                    "avg_cost_usd": round(spent[label] / counts[label], 6)}
            for label in counts
        }),
    }


def _latency(runs: list[RunStats]) -> dict[str, Any]:
    steps: dict[str, list[int]] = {}
    errors: Counter[str] = Counter()
    for stats in runs:
        for agent, values in stats.latencies.items():
            steps.setdefault(agent, []).extend(values)
        errors.update(stats.agent_errors)
    per_agent = {
        agent: {
            "steps": len(values), "avg_ms": round(sum(values) / len(values), 1), "p95_ms": percentile(values, 0.95),
            "max_ms": float(max(values)), "errors": errors[agent],
        }
        for agent, values in sorted(steps.items())
    }
    finished = [float(stats.active_ms) for stats in runs if stats.verdicts]
    return {
        "per_agent": per_agent,
        "verdict_run_avg_ms": round(sum(finished) / len(finished), 1) if finished else 0.0,
        "verdict_run_p95_ms": percentile(finished, 0.95),
    }


def _cache(runs: list[RunStats]) -> dict[str, Any]:
    layers = {layer: [0, 0] for layer in CACHE_LAYERS}
    for stats in runs:
        for layer, (hits, lookups) in stats.cache.items():
            counts = layers.setdefault(layer, [0, 0])
            counts[0] += hits
            counts[1] += lookups
    hits, lookups = sum(c[0] for c in layers.values()), sum(c[1] for c in layers.values())
    return {
        "hits": hits, "lookups": lookups, "rate": rate(hits, lookups),
        "by_layer": {layer: {"hits": c[0], "lookups": c[1], "rate": rate(c[0], c[1])} for layer, c in layers.items()},
    }


def _fallbacks(runs: list[RunStats]) -> dict[str, Any]:
    scored: Counter[str] = Counter()
    fell_back: Counter[str] = Counter()
    for stats in runs:
        scored.update(stats.scored)
        fell_back.update(stats.fallbacks)
    return {
        "scorer": sum(fell_back.values()), "scored": sum(scored.values()),
        "rate": rate(sum(fell_back.values()), sum(scored.values())),
        "by_dimension": {
            dimension: {"scored": scored[dimension], "fallbacks": fell_back[dimension]} for dimension in sorted(scored)
        },
    }


def _approvals(runs: list[RunStats]) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    actions: dict[str, dict[str, int]] = {}
    for stats in runs:
        totals.update(stats.approvals)
        for key, count in stats.approval_actions.items():
            action, _, decision = key.rpartition(":")
            entry = actions.setdefault(action, {"approved": 0, "declined": 0})
            entry[decision] = entry.get(decision, 0) + count
    decided = totals["approved"] + totals["declined"]
    return {
        "requested": totals["requested"], "approved": totals["approved"], "declined": totals["declined"],
        "pending": max(0, totals["requested"] - decided),
        "by_decision": {"approved": totals["approved"], "declined": totals["declined"]},
        "by_action": dict(sorted(actions.items())),
    }


def _blocked(runs: list[RunStats]) -> dict[str, Any]:
    rules: Counter[str] = Counter()
    for stats in runs:
        rules.update(stats.sanitised)
    inputs, pages = sum(stats.blocked_inputs for stats in runs), sum(rules.values())
    return {"total": inputs + pages, "input_guard": inputs, "sanitiser": pages, "by_rule": dict(sorted(rules.items()))}


def run_line(stats: RunStats) -> dict[str, Any]:
    row = stats.row().model_dump(mode="json")
    return {**row, "kind": stats.kind or "other", "verdicts": list(stats.verdicts), "errors": stats.errors}


def summarise(runs: Iterable[RunStats], recent_runs: int = 20, now: datetime | None = None) -> dict[str, Any]:
    """Every figure is derived from the trace records received; nothing is read from another service."""
    newest = sorted(
        runs, key=lambda stats: (stats.updated_at or datetime.min.replace(tzinfo=UTC), stats.run_id), reverse=True
    )
    cost, cache = _cost(newest), _cache(newest)
    return {
        "generated_at": (now or datetime.now(UTC)).isoformat(),
        "runs": {
            "total": len(newest),
            "by_status": dict(sorted(Counter(stats.final_status for stats in newest).items())),
            "by_kind": dict(sorted(Counter(stats.kind or "other" for stats in newest).items())),
        },
        "steps": sum(stats.steps for stats in newest),
        "errors": sum(stats.errors for stats in newest),
        "tokens": {"in": sum(s.tokens_in for s in newest), "out": sum(s.tokens_out for s in newest)},
        "verdicts": verdict_counts(newest),
        "cost": cost,
        "cost_per_verdict_usd": cost["per_verdict_usd"],
        "latency": _latency(newest),
        "cache": cache,
        "cache_hit_rate": cache["rate"],
        "fallbacks": _fallbacks(newest),
        "approvals": _approvals(newest),
        "blocked_injections": _blocked(newest),
        "recent_runs": [run_line(stats) for stats in newest[:recent_runs]],
    }
