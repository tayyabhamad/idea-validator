"""Drift reports: what the knowledge base, the niches and the verdicts look like now, and what moved.

Everything here is a pure function of its arguments. The service fetches the inputs
(`GET kb/stats`, `GET analyst/niches`, the verdicts of recent traces) and stores the result.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import DriftThresholds
from .ledger import RunStats, as_utc
from .summary import by_label


def _number(value: Any) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0


def _shares(counts: dict[str, int]) -> dict[str, float]:
    total = sum(counts.values())
    return {name: round(count / total, 4) for name, count in counts.items()} if total else {}


def _moment(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


# --------------------------------------------------------------------------- the three sections


def kb_section(stats: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Freshness and counts by source, from the knowledge base's `GET /stats`."""
    by_source = {
        str(name): int(_number(count)) for name, count in sorted((stats.get("by_source") or {}).items())
    }
    newest = _moment(stats.get("newest_fetched_at"))
    return {
        "cards": int(_number(stats.get("cards"))),
        "product_cards": int(_number(stats.get("product_cards"))),
        "chunks": int(_number(stats.get("chunks"))),
        "by_source": by_source,
        "source_share": _shares(by_source),
        "newest_fetched_at": newest.isoformat() if newest else None,
        "freshness_days": round((now - newest).total_seconds() / 86400, 2) if newest else None,
        "index_version": str(stats.get("index_version") or ""),
    }


def niche_section(niches: list[Any], product_cards: int | None) -> dict[str, Any]:
    """Niche coverage, from the analyst's `GET /niches`: the share of product cards that sit in a niche."""
    items = [niche for niche in niches if isinstance(niche, dict)]
    in_niches = int(sum(_number(niche.get("size")) for niche in items))
    coverage = round(min(1.0, in_niches / product_cards), 4) if product_cards else None
    trends = Counter(str(niche.get("trend_label") or "flat") for niche in items)
    return {"count": len(items), "cards_in_niches": in_niches, "coverage": coverage, "by_trend": dict(sorted(trends.items()))}


def verdict_section(runs: Iterable[RunStats], recent_runs: int) -> dict[str, Any]:
    """The verdict labels of the newest runs that ended with one. `runs` must be newest first."""
    counts: Counter[str] = Counter()
    used = 0
    for stats in runs:
        if not stats.verdicts:
            continue
        if used >= recent_runs:
            break
        used += 1
        counts.update(stats.verdicts)
    ordered: dict[str, int] = by_label(dict(counts))
    return {"runs": used, "total": sum(ordered.values()), "counts": ordered, "share": _shares(ordered)}


# --------------------------------------------------------------------------- comparison


def _moved(change: float, threshold: float) -> bool:
    """Past the threshold. Rounded first, so 0.2 - 0.05 (0.15000000000000002 in floats) is not past 0.15."""
    return round(change, 6) > threshold


def _flag(metric: str, message: str, *, current: Any, previous: Any, threshold: float) -> dict[str, Any]:
    return {"metric": metric, "previous": previous, "current": current, "threshold": threshold, "message": message}


def compare(current: dict[str, Any], previous: dict[str, Any] | None, limits: DriftThresholds) -> list[dict[str, Any]]:
    """The values that moved further than their threshold since the previous report.

    Freshness is checked on its own (it needs no earlier report). A section that is missing on
    either side, because its service did not answer, is not compared.
    """
    flags: list[dict[str, Any]] = []
    kb, niches, verdicts = current.get("kb"), current.get("niches"), current.get("verdicts")

    if kb and kb.get("freshness_days") is not None and kb["freshness_days"] > limits.freshness_max_days:
        flags.append(_flag(
            "kb.freshness_days", f"the newest fetch is {kb['freshness_days']} days old",
            current=kb["freshness_days"], previous=None, threshold=limits.freshness_max_days,
        ))
    if previous is None:
        return flags
    old_kb, old_niches, old_verdicts = previous.get("kb"), previous.get("niches"), previous.get("verdicts")

    if kb and old_kb:
        before, now = old_kb.get("cards") or 0, kb.get("cards") or 0
        if before and _moved((before - now) / before, limits.card_count_drop):
            flags.append(_flag(
                "kb.cards", f"the knowledge base lost {(before - now) / before:.0%} of its cards",
                current=now, previous=before, threshold=limits.card_count_drop,
            ))
        shares, old_shares = kb.get("source_share") or {}, old_kb.get("source_share") or {}
        for source in sorted(set(shares) | set(old_shares)):
            before, now = old_shares.get(source, 0.0), shares.get(source, 0.0)
            if _moved(abs(now - before), limits.source_share_shift):
                flags.append(_flag(
                    f"kb.source_share.{source}", f"{source} went from {before:.0%} to {now:.0%} of all cards",
                    current=now, previous=before, threshold=limits.source_share_shift,
                ))

    if niches and old_niches:
        before, now = old_niches.get("count") or 0, niches.get("count") or 0
        if before and _moved(abs(now - before) / before, limits.niche_count_shift):
            flags.append(_flag(
                "niches.count", f"the number of niches went from {before} to {now}",
                current=now, previous=before, threshold=limits.niche_count_shift,
            ))
        before, now = old_niches.get("coverage"), niches.get("coverage")
        if before is not None and now is not None and _moved(abs(now - before), limits.niche_coverage_shift):
            flags.append(_flag(
                "niches.coverage", f"niche coverage went from {before:.0%} to {now:.0%} of product cards",
                current=now, previous=before, threshold=limits.niche_coverage_shift,
            ))

    enough = limits.min_verdicts
    if verdicts and old_verdicts and verdicts.get("total", 0) >= enough and old_verdicts.get("total", 0) >= enough:
        shares, old_shares = verdicts.get("share") or {}, old_verdicts.get("share") or {}
        for label in by_label({label: 0 for label in set(shares) | set(old_shares)}):
            before, now = old_shares.get(label, 0.0), shares.get(label, 0.0)
            if _moved(abs(now - before), limits.verdict_share_shift):
                flags.append(_flag(
                    f"verdicts.share.{label}", f"{label} went from {before:.0%} to {now:.0%} of recent verdicts",
                    current=now, previous=before, threshold=limits.verdict_share_shift,
                ))
    return flags


def build_report(
    *,
    now: datetime,
    limits: DriftThresholds,
    config_version: str,
    kb: dict[str, Any] | None,
    niches: dict[str, Any] | None,
    verdicts: dict[str, Any],
    errors: dict[str, str],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    report: dict[str, Any] = {
        "id": f"drift-{stamp}",
        "created_at": now.astimezone(UTC).isoformat(),
        "config_version": config_version,
        "kb": kb,
        "niches": niches,
        "verdicts": verdicts,
        "errors": errors,
        "thresholds": asdict(limits),
        "previous": {"id": previous.get("id"), "created_at": previous.get("created_at")} if previous else None,
    }
    report["flags"] = compare(report, previous, limits)
    # `shift`: something moved. `incomplete`: nothing moved, but a source could not be read.
    report["status"] = "shift" if report["flags"] else ("incomplete" if errors else "ok")
    return report


# --------------------------------------------------------------------------- files


def write_report(folders: list[Path], report: dict[str, Any]) -> str | None:
    """Save the report as `<id>.json` in the first folder that can be written. Returns the path, or None."""
    for folder in folders:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{report['id']}.json"
            path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        except OSError:
            continue
        return str(path)
    return None


def newest_report(folders: list[Path]) -> dict[str, Any] | None:
    """The latest report on disk; the timestamp in the file name sorts by time."""
    files = sorted((path for folder in folders if folder.is_dir() for path in folder.glob("drift-*.json")),
                   key=lambda path: path.name, reverse=True)
    for path in files:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict):
            return report
    return None
