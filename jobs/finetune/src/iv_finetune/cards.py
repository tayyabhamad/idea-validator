"""Idea cards and evidence for dataset building.

Cards come from a knowledge-base snapshot file (`.jsonl` or `.jsonl.gz`, one `IdeaCard` per line)
or from a running knowledge base (`GET /cards`). Evidence is either retrieved from the running
knowledge base (`POST /search`) or picked by the small word-overlap index below, which needs
nothing but the cards.
"""

from __future__ import annotations

import gzip
import json
import math
import random
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from ivcommon.schemas import EvidenceItem, IdeaCard, SearchFilters, SearchRequest, SearchResponse

from .common import PipelineError

_WORD = re.compile(r"[a-z0-9][a-z0-9+#-]*")
_STOP = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has", "have", "i", "if", "in", "into", "is", "it", "its", "my", "of", "on", "or", "our", "so", "that", "the", "their", "this", "to", "was", "we", "were", "what", "when", "which", "who", "will", "with", "you", "your", "not", "no", "can", "do", "does", "than", "then", "there", "these", "they", "them", "he", "she", "his", "her", "us", "about", "after", "all", "also", "any", "been", "more", "most", "other", "some", "such", "only", "over", "very"]
)


# --------------------------------------------------------------------------- reading cards


def read_snapshot(path: str | Path) -> list[IdeaCard]:
    """One JSON object per line: an `IdeaCard`, or a wrapper with the card under `card`."""
    file = Path(path)
    if not file.is_file():
        raise PipelineError(f"snapshot file not found: {file}")
    opener: Any = gzip.open if file.suffix == ".gz" else open
    cards: dict[str, IdeaCard] = {}
    skipped = 0
    with opener(file, "rt", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                if isinstance(raw, dict) and isinstance(raw.get("card"), dict):
                    raw = raw["card"]
                card = IdeaCard.model_validate(raw)
            except (ValueError, ValidationError):
                skipped += 1
                continue
            cards[card.id] = card
    if not cards:
        raise PipelineError(f"{file} holds no valid IdeaCard ({skipped} line(s) skipped)")
    if skipped:
        print(f"snapshot: skipped {skipped} line(s) that are not an IdeaCard")
    return list(cards.values())


def fetch_cards(kb_url: str, client: httpx.Client, page_size: int = 200, max_cards: int = 50_000) -> list[IdeaCard]:
    """Page through `GET /cards` until the reported total, an empty page, or the bound."""
    cards: dict[str, IdeaCard] = {}
    offset = 0
    while offset < max_cards:
        response = client.get(f"{kb_url.rstrip('/')}/cards", params={"offset": offset, "limit": page_size})
        response.raise_for_status()
        page = response.json() or {}
        items = page.get("items") or []
        if not items:
            break
        for item in items:
            card = IdeaCard.model_validate(item)
            cards[card.id] = card
        offset += len(items)
        total = page.get("total")
        if isinstance(total, int) and offset >= total:
            break
    if not cards:
        raise PipelineError(f"{kb_url} returned no cards")
    return list(cards.values())


def kb_search(kb_url: str, client: httpx.Client, query: str, top_k: int, kinds: Sequence[str] = ()) -> list[EvidenceItem]:
    """Evidence exactly as the validators get it: `POST /search` on the running knowledge base."""
    request = SearchRequest(
        query=query[:2000], top_k=top_k, filters=SearchFilters(kinds=list(kinds) or None), run_id="finetune-dataset"
    )
    response = client.post(f"{kb_url.rstrip('/')}/search", json=request.model_dump(mode="json"))
    response.raise_for_status()
    return SearchResponse.model_validate(response.json()).items


# --------------------------------------------------------------------------- chunks


def platforms_of(card: IdeaCard) -> list[str]:
    return list(dict.fromkeys([card.source, *(source.platform for source in card.sources)]))


def chunk_card(card: IdeaCard, window_words: int = 120, overlap_words: int = 20, max_windows: int = 12) -> list[tuple[str, str]]:
    """(evidence id, text) pairs. Same rule as the knowledge base (`iv_kb.ingest.chunk_card`):
    c0 is name + summary + problem, c1.. are overlapping word windows of the text."""
    head = ". ".join(part.strip().rstrip(".") for part in (card.name, card.summary, card.problem) if part.strip())
    texts = [head + "."]
    words = card.text.split()
    if " ".join(words).lower().rstrip(".") in head.lower():
        words = []
    start = 0
    while start < len(words) and len(texts) <= max_windows:
        end = start + window_words
        if len(words) - end < window_words // 3:
            end = len(words)
        texts.append(" ".join(words[start:end]))
        start = end - overlap_words if end < len(words) else len(words)
    return [(f"{card.id}#c{n}", text) for n, text in enumerate(texts)]


def tokens(text: str) -> list[str]:
    return [word for word in _WORD.findall(text.lower()) if word not in _STOP and len(word) > 1]


def to_evidence(card: IdeaCard, evidence_id: str, text: str, rank_score: float | None = None) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id, card_id=card.id, quote=text, source=card.source, url=card.url,
        card_name=card.name, kind=card.kind, published_at=card.published_at, rank_score=rank_score,
    )


class LocalIndex:
    """TF-IDF cosine similarity over card chunks. Small and exact: no model, no service."""

    def __init__(self, cards: Iterable[IdeaCard], chunking: dict[str, int] | None = None) -> None:
        self.cards: dict[str, IdeaCard] = {card.id: card for card in cards}
        self.chunks: list[tuple[str, str, str]] = []  # (evidence id, card id, text)
        for card in self.cards.values():
            self.chunks += [(evidence_id, card.id, text) for evidence_id, text in chunk_card(card, **(chunking or {}))]
        counts = [Counter(tokens(text)) for _, _, text in self.chunks]
        document_frequency: Counter[str] = Counter()
        for count in counts:
            document_frequency.update(count.keys())
        total = max(1, len(self.chunks))
        self.idf = {term: math.log(1 + total / (1 + df)) for term, df in document_frequency.items()}
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for index, count in enumerate(counts):
            weights = {term: (1 + math.log(tf)) * self.idf[term] for term, tf in count.items()}
            norm = math.sqrt(sum(weight * weight for weight in weights.values())) or 1.0
            for term, weight in weights.items():
                self.postings[term].append((index, weight / norm))

    def _scores(self, query: str) -> dict[int, float]:
        count = Counter(tokens(query))
        weights = {term: (1 + math.log(tf)) * self.idf[term] for term, tf in count.items() if term in self.idf}
        norm = math.sqrt(sum(weight * weight for weight in weights.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)
        for term, weight in weights.items():
            for index, chunk_weight in self.postings[term]:
                scores[index] += weight / norm * chunk_weight
        return scores

    def search(self, query: str, top_k: int, kinds: Sequence[str] = (), max_per_card: int = 2) -> list[EvidenceItem]:
        """The `top_k` most similar chunks, at most `max_per_card` from one card."""
        ranked = sorted(self._scores(query).items(), key=lambda item: (-item[1], item[0]))
        found: list[EvidenceItem] = []
        per_card: Counter[str] = Counter()
        for index, score in ranked:
            evidence_id, card_id, text = self.chunks[index]
            card = self.cards[card_id]
            if (kinds and card.kind not in kinds) or per_card[card_id] >= max_per_card:
                continue
            per_card[card_id] += 1
            found.append(to_evidence(card, evidence_id, text, round(score, 4)))
            if len(found) >= top_k:
                break
        return found

    def card_similarity(self, query: str, kinds: Sequence[str] = ()) -> dict[str, float]:
        """Best chunk similarity (0 to 1) per card."""
        best: dict[str, float] = {}
        for index, score in self._scores(query).items():
            card_id = self.chunks[index][1]
            if kinds and self.cards[card_id].kind not in kinds:
                continue
            if score > best.get(card_id, 0.0):
                best[card_id] = min(1.0, score)
        return best

    def unrelated(self, query: str, count: int, rng: random.Random, below: float = 0.05) -> list[EvidenceItem]:
        """Chunks from cards that share next to nothing with the query."""
        scores = self._scores(query)
        picks: list[EvidenceItem] = []
        seen_cards: set[str] = set()
        if not self.chunks:
            return picks
        for _ in range(count * 40):
            index = rng.randrange(len(self.chunks))
            evidence_id, card_id, text = self.chunks[index]
            if card_id in seen_cards or scores.get(index, 0.0) >= below:
                continue
            seen_cards.add(card_id)
            picks.append(to_evidence(self.cards[card_id], evidence_id, text, round(scores.get(index, 0.0), 4)))
            if len(picks) >= count:
                break
        return picks
