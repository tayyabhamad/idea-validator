#!/usr/bin/env python3
"""Write every card of a running knowledge base to one snapshot file.

    python3 scripts/kb_snapshot.py --kb-url http://localhost:18001 --out data/kb/cards.jsonl.gz

The snapshot is one IdeaCard per line (gzip when the name ends in .gz), the format
`python -m iv_finetune.build_dataset --snapshot` and `eval/retrieval/make_corpus.py` read.
`--stats-out` also saves `GET /stats` as JSON. With `--min-cards` or `--min-platforms` the
script exits with code 1 when the knowledge base holds less than the course asks for
(1,500 product cards from at least 3 sources).

Standard library only, so it runs with any Python 3.10 or later, inside or outside the cluster.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

PAGE_SIZE = 500
MAX_CARDS = 200_000


def get_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (http or https, checked in main)
        return json.loads(response.read().decode("utf-8"))


def fetch_cards(kb_url: str, timeout: float, page_size: int = PAGE_SIZE) -> list[dict[str, Any]]:
    """Page through `GET /cards` until the reported total, an empty page, or the bound."""
    cards: dict[str, dict[str, Any]] = {}
    offset = 0
    while offset < MAX_CARDS:
        query = urllib.parse.urlencode({"offset": offset, "limit": page_size})
        page = get_json(f"{kb_url}/cards?{query}", timeout) or {}
        items = page.get("items") or []
        if not items:
            break
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                cards[str(item["id"])] = item
        offset += len(items)
        total = page.get("total")
        if isinstance(total, int) and offset >= total:
            break
    return list(cards.values())


def write_snapshot(cards: list[dict[str, Any]], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(out.name + ".partial")
    opener: Any = gzip.open if out.suffix == ".gz" else open
    with opener(partial, "wt", encoding="utf-8", newline="\n") as handle:
        for card in cards:
            handle.write(json.dumps(card, ensure_ascii=False, separators=(",", ":")) + "\n")
    partial.replace(out)  # a stopped run never leaves a half-written snapshot under the real name


def summarise(cards: list[dict[str, Any]]) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    by_source: dict[str, int] = {}
    for card in cards:
        kind = str(card.get("kind") or "product")
        by_kind[kind] = by_kind.get(kind, 0) + 1
        if kind == "product":
            source = str(card.get("source") or "unknown")
            by_source[source] = by_source.get(source, 0) + 1
    return {
        "cards": len(cards),
        "product_cards": by_kind.get("product", 0),
        "by_kind": dict(sorted(by_kind.items())),
        "product_cards_by_source": dict(sorted(by_source.items())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kb-url", required=True, help="base URL of the knowledge base, for example http://localhost:18001")
    parser.add_argument("--out", required=True, help="snapshot file: .jsonl or .jsonl.gz")
    parser.add_argument("--stats-out", help="also save GET /stats to this JSON file")
    parser.add_argument("--min-cards", type=int, default=0, help="fail when there are fewer product cards than this")
    parser.add_argument("--min-platforms", type=int, default=0, help="fail when product cards come from fewer sources than this")
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args(argv)

    kb_url = args.kb_url.rstrip("/")
    if not kb_url.startswith(("http://", "https://")):
        print("error: --kb-url must start with http:// or https://", file=sys.stderr)
        return 2

    try:
        cards = fetch_cards(kb_url, args.timeout)
        stats = get_json(f"{kb_url}/stats", args.timeout) if args.stats_out else None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"error: the knowledge base at {kb_url} did not answer: {exc}", file=sys.stderr)
        return 1
    if not cards:
        print(f"error: {kb_url} returned no cards", file=sys.stderr)
        return 1

    out = Path(args.out)
    write_snapshot(cards, out)
    summary = summarise(cards)
    if args.stats_out:
        stats_file = Path(args.stats_out)
        stats_file.parent.mkdir(parents=True, exist_ok=True)
        stats_file.write_text(json.dumps({"snapshot": summary, "stats": stats}, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"snapshot": str(out), **summary}))

    problems = []
    if summary["product_cards"] < args.min_cards:
        problems.append(f"{summary['product_cards']} product cards, {args.min_cards} are needed")
    platforms = len(summary["product_cards_by_source"])
    if platforms < args.min_platforms:
        problems.append(f"product cards come from {platforms} source(s), {args.min_platforms} are needed")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
