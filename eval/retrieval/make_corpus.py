"""Freeze a retrieval corpus from a running knowledge base.

    .venv/Scripts/python.exe eval/retrieval/make_corpus.py --size 400

Reads every card from `GET {kb_url}/cards`, keeps all cards that golden.jsonl expects plus a
deterministic sample of distractors, and writes corpus.jsonl (one IdeaCard per line, sorted by id).
Afterwards run `run_eval.py --update-baseline` and review the new numbers in the pull request.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _path in (ROOT / "libs" / "common", ROOT / "services" / "kb" / "src"):
    if str(_path) not in sys.path:  # run as a script, outside pytest
        sys.path.insert(0, str(_path))

from ivcommon import clients  # noqa: E402
from ivcommon.schemas import IdeaCard  # noqa: E402
from ivcommon.settings import settings  # noqa: E402

PAGE = 200


async def fetch_cards(kb_url: str) -> list[IdeaCard]:
    cards: list[IdeaCard] = []
    while True:
        page = await clients.get(f"{kb_url}/cards", params={"offset": len(cards), "limit": PAGE})
        cards += [IdeaCard.model_validate(row) for row in page["items"]]
        if not page["items"] or len(cards) >= page["total"]:
            return cards


def expected_ids(golden: Path) -> set[str]:
    if not golden.exists():
        return set()
    rows = [json.loads(line) for line in golden.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {card_id for row in rows for card_id in row.get("expected_card_ids", [])}


def select(cards: list[IdeaCard], expected: set[str], size: int, seed: str = "iv") -> list[IdeaCard]:
    """Every expected card, then distractors in a fixed pseudo-random order, `size` cards in all."""
    def order(card: IdeaCard) -> str:
        return hashlib.sha1(f"{seed}:{card.id}".encode()).hexdigest()

    keep = [card for card in cards if card.id in expected]
    distractors = sorted((card for card in cards if card.id not in expected), key=order)
    return sorted(keep + distractors[: max(size - len(keep), 0)], key=lambda card: card.id)


def write_corpus(cards: list[IdeaCard], out: Path) -> None:
    with out.open("w", encoding="utf-8", newline="\n") as file:
        for card in cards:
            file.write(json.dumps(card.model_dump(mode="json"), ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kb-url", default=settings.kb_url)
    parser.add_argument("--out", type=Path, default=HERE / "corpus.jsonl")
    parser.add_argument("--golden", type=Path, default=HERE / "golden.jsonl")
    parser.add_argument("--size", type=int, default=400, help="cards in the frozen corpus (200 to 500 is enough)")
    parser.add_argument("--seed", default="iv")
    args = parser.parse_args(argv)

    cards = asyncio.run(fetch_cards(args.kb_url.rstrip("/")))
    expected = expected_ids(args.golden)
    missing = sorted(expected - {card.id for card in cards})
    chosen = select(cards, expected, args.size, args.seed)
    write_corpus(chosen, args.out)
    summary: dict[str, Any] = {"kb_cards": len(cards), "corpus_cards": len(chosen), "out": str(args.out),
                               "expected_cards_missing_from_kb": missing}
    print(json.dumps(summary))
    if missing:
        print("golden.jsonl expects cards the knowledge base does not have: rewrite those queries", file=sys.stderr)
    return 1 if missing or not chosen else 0


if __name__ == "__main__":
    raise SystemExit(main())
