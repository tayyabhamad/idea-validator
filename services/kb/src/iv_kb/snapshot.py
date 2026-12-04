"""Snapshot of the cards and their sources, so the system does not depend on a website being up.

    python -m iv_kb.snapshot export <file.jsonl.gz>
    python -m iv_kb.snapshot import <file.jsonl.gz>

The file is gzip-compressed JSON lines: a header line, then one line per card with its canonical
key. Import stores the cards and rebuilds their chunks and vectors; it can be repeated safely.
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from ivcommon.schemas import IdeaCard
from ivcommon.settings import settings

from .interfaces import Repository
from .kb import VERSION_KEY, KnowledgeBase

FORMAT = "iv-kb-snapshot/1"
IMPORT_BATCH = 200
log = logging.getLogger("iv_kb.snapshot")


def export_snapshot(repo: Repository, path: str | Path) -> int:
    """Write every card with its sources. Returns the number of cards."""
    count = 0
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.write(json.dumps({"format": FORMAT, "exported_at": datetime.now(UTC).isoformat()}) + "\n")
        for key, card in repo.iter_cards():
            file.write(json.dumps({"canonical_key": key, "card": card.model_dump(mode="json")}) + "\n")
            count += 1
    return count


def import_snapshot(kb: KnowledgeBase, path: str | Path) -> tuple[int, int]:
    """Store the cards of a snapshot and index them. Returns (cards, chunks)."""
    cards = chunks = 0
    batch: list[tuple[str, IdeaCard]] = []
    with gzip.open(path, "rt", encoding="utf-8") as file:
        header = json.loads(file.readline() or "{}")
        if header.get("format") != FORMAT:
            raise ValueError(f"{path} is not a {FORMAT} file")
        for line in file:
            if not line.strip():
                continue
            row = json.loads(line)
            batch.append((str(row["canonical_key"]), IdeaCard.model_validate(row["card"])))
            if len(batch) == IMPORT_BATCH:
                chunks += kb.import_cards(batch)
                cards += len(batch)
                batch = []
    if batch:
        chunks += kb.import_cards(batch)
        cards += len(batch)
    return cards, chunks


def _bump_index_version() -> None:
    """Cached search results were computed on the old index."""
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url)
        client.incr(VERSION_KEY)
        client.close()
    except Exception as exc:
        log.warning("index version not bumped (restart kb or flush its cache): %s", exc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_kb.snapshot", description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["export", "import"])
    parser.add_argument("file", help="snapshot file, for example kb-2026-12-04.jsonl.gz")
    args = parser.parse_args(argv)
    kb = KnowledgeBase.from_settings()
    if args.action == "export":
        kb.repo.init()
        print(json.dumps({"action": "export", "file": args.file, "cards": export_snapshot(kb.repo, args.file)}))
    else:
        kb.start()
        cards, chunks = import_snapshot(kb, args.file)
        _bump_index_version()
        print(json.dumps({"action": "import", "file": args.file, "cards": cards, "chunks": chunks}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
