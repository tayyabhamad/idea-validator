"""CLI for the scout CronJobs.

    python -m iv_scouts.run --source hn|github|yc|producthunt|all --months 24 --max-pages N

Collects from the chosen source, posts the items to the knowledge base in batches and starts
an ingestion run. Prints one JSON summary line. The exit code is 1 only when every source
that was tried failed; a source that is skipped (Product Hunt without a token) is not a failure.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime

from .config import load_config
from .runner import ALL_SOURCES, Scouts, Summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m iv_scouts.run", description="Collect raw items from public sources.")
    parser.add_argument("--source", choices=[*ALL_SOURCES, "all"], default="all")
    parser.add_argument("--months", type=int, default=None, help="complete months to cover (default: scouts.yaml)")
    parser.add_argument(
        "--max-pages", type=int, default=None,
        help="most tool fetches for each source (default: the source's max_pages in scouts.yaml)",
    )
    parser.add_argument("--run-id", default="", help="trace id of this run (default: scout-<UTC time>)")
    parser.add_argument("--no-ingest", action="store_true", help="do not start an ingestion run afterwards")
    return parser.parse_args(argv)


async def execute(args: argparse.Namespace, scouts: Scouts | None = None) -> Summary:
    scouts = scouts or Scouts(load_config())
    sources = list(ALL_SOURCES) if args.source == "all" else [args.source]
    run_id = args.run_id or f"scout-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    return await scouts.run(
        sources, months=args.months, pages_per_source=args.max_pages, run_id=run_id,
        ingest=False if args.no_ingest else None,
    )


def report(summary: Summary) -> int:
    line = {**summary.public(), "ingestion": summary.ingestion, "failed": summary.all_failed}
    sys.stdout.write(json.dumps(line) + "\n")
    sys.stdout.flush()
    return 1 if summary.all_failed else 0


def main(argv: list[str] | None = None) -> int:
    return report(asyncio.run(execute(parse_args(argv))))


if __name__ == "__main__":
    raise SystemExit(main())
