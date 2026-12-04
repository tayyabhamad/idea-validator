"""Ingestion job (M6i), run as a Kubernetes CronJob after the scouts: `python -m iv_kb.ingest_job`.

1. POST kb/ingest/run until nothing is pending (bounded by job.max_rounds).
2. POST analyst/recompute, then POST agentops/drift/run.
3. Print one JSON summary and exit non-zero when a step failed, when the newest card is older
   than job.freshness_max_age_days, or when there are fewer than job.min_product_cards product cards.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from ivcommon import clients
from ivcommon.schemas import IngestionRun, KBStats
from ivcommon.settings import settings

from .config import KBConfig, load_config

COUNTERS = ("seen", "added", "merged", "dropped", "chunks")


async def ingest_until_empty(config: KBConfig) -> dict[str, int]:
    totals = dict.fromkeys(("rounds", *COUNTERS), 0)
    for _ in range(config.job_max_rounds):
        raw = await clients.post(f"{settings.kb_url}/ingest/run", {}, timeout=config.job_timeout_s, retries=1)
        run = IngestionRun.model_validate(raw)
        totals["rounds"] += 1
        for name in COUNTERS:
            totals[name] += getattr(run, name)
        if run.seen == 0:
            return totals
    raise RuntimeError(f"raw items still pending after {config.job_max_rounds} rounds")


def check(stats: KBStats, config: KBConfig, now: datetime) -> dict[str, bool]:
    newest = stats.newest_fetched_at
    if newest is not None and newest.tzinfo is None:
        newest = newest.replace(tzinfo=UTC)
    limit = timedelta(days=config.freshness_max_age_days)
    return {
        "fresh": newest is not None and now - newest <= limit,
        "enough_product_cards": stats.product_cards >= config.min_product_cards,
    }


async def run(config: KBConfig | None = None, now: datetime | None = None) -> dict[str, Any]:
    config = config or load_config()
    summary: dict[str, Any] = {"ingestion": None, "recompute": None, "drift": None, "stats": None,
                               "checks": {}, "errors": []}

    async def step(name: str, call: Any) -> Any:
        try:
            summary[name] = await call
        except Exception as exc:  # a failed step is reported and fails the job, later steps still run
            summary["errors"].append(f"{name}: {type(exc).__name__}: {exc}"[:300])
        return summary[name]

    await step("ingestion", ingest_until_empty(config))
    await step("recompute", clients.post(f"{settings.analyst_url}/recompute", timeout=config.job_timeout_s))
    await step("drift", clients.post(f"{settings.agentops_url}/drift/run", timeout=config.job_timeout_s))
    raw_stats = await step("stats", clients.get(f"{settings.kb_url}/stats", timeout=60.0))
    if raw_stats is not None:
        summary["checks"] = check(KBStats.model_validate(raw_stats), config, now or datetime.now(UTC))
    summary["limits"] = {"freshness_max_age_days": config.freshness_max_age_days,
                         "min_product_cards": config.min_product_cards}
    summary["ok"] = not summary["errors"] and bool(summary["checks"]) and all(summary["checks"].values())
    return summary


def main() -> int:
    summary = asyncio.run(run())
    print(json.dumps(summary, default=str))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
