"""In-memory implementations of the four interfaces.

Unit tests run on these, with no Postgres, Qdrant or model. `MemoryRepository` is also what the
retrieval evaluation and the snapshot tests use to hold a frozen corpus.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime
from typing import Any

from ivcommon.schemas import IdeaCard, IngestionRun, RawItem

from .interfaces import Chunk, Embedding, Filters, Hit, KBStatsFull, Point, StoredRaw

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(["a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "with"])


def raw_fingerprint(item: RawItem) -> str:
    """Hash of the fields that decide the card. `extra` (points, stars) changes on every fetch and is left out."""
    parts = [item.url, item.title, item.text, ",".join(item.tags), str(item.published_at), item.kind]
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- storage


class MemoryRepository:
    """Dict-backed stand-in for the Postgres schema `kb`."""

    def __init__(self) -> None:
        self.cards: dict[str, IdeaCard] = {}
        self.keys: dict[str, str] = {}
        self.chunks: dict[str, Chunk] = {}
        self.raw: dict[tuple[str, str], dict[str, Any]] = {}
        self.runs: list[tuple[IngestionRun, datetime, datetime]] = []
        self.up = True

    def init(self) -> None:
        self.ping()

    def ping(self) -> bool:
        if not self.up:
            raise ConnectionError("repository is down")
        return True

    # ------------------------------------------------------------------ raw items
    def add_raw(self, items: Sequence[RawItem], fetched_at: datetime) -> tuple[int, int]:
        queued = 0
        for item in items:
            key = (item.source, item.external_id)
            fingerprint = raw_fingerprint(item)
            row = self.raw.get(key)
            if row is None or row["fingerprint"] != fingerprint:
                self.raw[key] = {"item": item.model_copy(deep=True), "fetched_at": fetched_at,
                                 "fingerprint": fingerprint, "status": "pending",
                                 "card_id": row["card_id"] if row else None, "seq": len(self.raw)}
                queued += 1
                continue
            row["fetched_at"] = fetched_at  # seen again, unchanged: only the freshness moves
            card = self.cards.get(row["card_id"] or "")
            if card is not None:
                card.fetched_at = max(t for t in (card.fetched_at, fetched_at) if t is not None)
                for source in card.sources:
                    if source.platform == item.source and source.external_id == item.external_id:
                        source.fetched_at = fetched_at
        return len(items), queued

    def pending_raw(self, limit: int) -> list[StoredRaw]:
        rows = sorted((r for r in self.raw.values() if r["status"] == "pending"), key=lambda r: r["seq"])
        return [StoredRaw(r["item"].model_copy(deep=True), r["fetched_at"]) for r in rows[:limit]]

    def mark_raw(self, source: str, external_id: str, status: str, card_id: str | None) -> None:
        row = self.raw[(source, external_id)]
        row["status"], row["card_id"] = status, card_id

    # ------------------------------------------------------------------ cards
    def get_cards(self, card_ids: Iterable[str]) -> dict[str, IdeaCard]:
        return {i: self.cards[i].model_copy(deep=True) for i in set(card_ids) if i in self.cards}

    def upsert_card(self, card: IdeaCard, canonical_key: str) -> None:
        stored = card.model_copy(deep=True)
        previous = self.cards.get(card.id)
        if previous is not None:
            known = {(s.platform, s.url) for s in stored.sources}
            stored.sources = [*(s for s in previous.sources if (s.platform, s.url) not in known), *stored.sources]
        self.cards[card.id] = stored
        self.keys.setdefault(card.id, canonical_key)

    def list_cards(self, offset: int, limit: int, kind: str | None = None) -> tuple[list[IdeaCard], int]:
        rows = [c for _, c in sorted(self.cards.items()) if kind is None or c.kind == kind]
        return [c.model_copy(deep=True) for c in rows[offset : offset + limit]], len(rows)

    def list_card_ids(self, offset: int, limit: int) -> tuple[list[str], int]:
        ids = sorted(self.cards)
        return ids[offset : offset + limit], len(ids)

    def iter_cards(self) -> Iterator[tuple[str, IdeaCard]]:
        for card_id in sorted(self.cards):
            yield self.keys[card_id], self.cards[card_id].model_copy(deep=True)

    def set_niches(self, assignments: dict[str, str]) -> list[str]:
        updated = [card_id for card_id in assignments if card_id in self.cards]
        for card_id in updated:
            self.cards[card_id].niche_id = assignments[card_id]
        return updated

    # ------------------------------------------------------------------ chunks
    def replace_chunks(self, card_id: str, chunks: Sequence[Chunk]) -> list[str]:
        keep = {c.evidence_id for c in chunks}
        stale = [i for i, c in self.chunks.items() if c.card_id == card_id and i not in keep]
        for evidence_id in stale:
            del self.chunks[evidence_id]
        self.chunks.update({c.evidence_id: c for c in chunks})
        return stale

    def get_chunks(self, evidence_ids: Iterable[str]) -> dict[str, Chunk]:
        return {i: self.chunks[i] for i in set(evidence_ids) if i in self.chunks}

    # ------------------------------------------------------------------ runs and stats
    def add_run(self, run: IngestionRun, started_at: datetime, finished_at: datetime) -> None:
        self.runs.append((run.model_copy(), started_at, finished_at))

    def stats(self) -> KBStatsFull:
        cards = list(self.cards.values())
        fetched = [c.fetched_at for c in cards if c.fetched_at is not None]
        published = [c.published_at for c in cards if c.published_at is not None]
        platforms = [{s.platform for s in c.sources} | {c.source} for c in cards]
        return KBStatsFull(
            cards=len(cards),
            product_cards=sum(c.kind == "product" for c in cards),
            chunks=len(self.chunks),
            by_source=dict(Counter(c.source for c in cards)),
            by_kind=dict(Counter(c.kind for c in cards)),
            by_platform=dict(Counter(p for group in platforms for p in group)),
            multi_platform_cards=sum(len(group) > 1 for group in platforms),
            cards_with_niche=sum(c.niche_id is not None for c in cards),
            newest_fetched_at=max(fetched, default=None),
            oldest_fetched_at=min(fetched, default=None),
            newest_published_at=max(published, default=None),
            oldest_published_at=min(published, default=None),
            pending_raw=sum(r["status"] == "pending" for r in self.raw.values()),
            last_ingestion_at=self.runs[-1][2] if self.runs else None,
        )


# --------------------------------------------------------------------------- vector index


def _matches(payload: dict[str, Any], filters: Filters) -> bool:
    sources = payload.get("source") or []
    if filters.sources and not set(filters.sources) & set([sources] if isinstance(sources, str) else sources):
        return False
    if filters.niches and payload.get("niche_id") not in filters.niches:
        return False
    if filters.kinds and payload.get("kind") not in filters.kinds:
        return False
    if filters.ts_from is not None or filters.ts_to is not None:
        ts = payload.get("published_ts")
        if ts is None or (filters.ts_from is not None and ts < filters.ts_from):
            return False
        if filters.ts_to is not None and ts > filters.ts_to:
            return False
    return True


class MemoryIndex:
    """Brute-force stand-in for the Qdrant collection: cosine + IDF-weighted sparse, fused with RRF."""

    RRF_K = 2

    def __init__(self) -> None:
        self.points: dict[str, Point] = {}
        self.up = True

    def init(self) -> None:
        self.ping()

    def ping(self) -> bool:
        if not self.up:
            raise ConnectionError("vector index is down")
        return True

    def upsert(self, points: Sequence[Point]) -> None:
        self.points.update({p.evidence_id: p for p in points})

    def delete(self, evidence_ids: Sequence[str]) -> None:
        for evidence_id in evidence_ids:
            self.points.pop(evidence_id, None)

    def set_payload(self, card_ids: Sequence[str], payload: dict[str, Any]) -> None:
        wanted = set(card_ids)
        for evidence_id, point in self.points.items():
            if point.card_id in wanted:
                self.points[evidence_id] = Point(point.evidence_id, point.card_id, point.embedding,
                                                 {**point.payload, **payload})

    def search(self, query: Embedding, filters: Filters, limit: int, prefetch_limit: int) -> list[Hit]:
        candidates = [p for p in self.points.values() if _matches(p.payload, filters)]
        # Ties are broken by evidence id, so the order never depends on insertion order.
        dense = sorted(
            candidates,
            key=lambda p: (-sum(a * b for a, b in zip(query.dense, p.embedding.dense, strict=True)), p.evidence_id),
        )
        frequency = Counter(i for p in self.points.values() for i in set(p.embedding.sparse_indices))
        total = len(self.points)
        weights = {i: math.log(1 + (total - frequency[i] + 0.5) / (frequency[i] + 0.5)) for i in query.sparse_indices}

        def sparse_score(point: Point) -> float:
            values = dict(zip(point.embedding.sparse_indices, point.embedding.sparse_values, strict=True))
            return sum(weights[i] * values.get(i, 0.0) for i in query.sparse_indices)

        sparse = sorted((p for p in candidates if sparse_score(p) > 0), key=lambda p: (-sparse_score(p), p.evidence_id))
        fused: dict[str, float] = {}
        for ranking in (dense[:prefetch_limit], sparse[:prefetch_limit]):
            for rank, point in enumerate(ranking):
                fused[point.evidence_id] = fused.get(point.evidence_id, 0.0) + 1.0 / (self.RRF_K + rank + 1)
        ordered = sorted(fused.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
        return [Hit(evidence_id, self.points[evidence_id].card_id, score) for evidence_id, score in ordered]

    def dense_vectors(self, evidence_ids: Sequence[str]) -> dict[str, list[float]]:
        return {i: self.points[i].embedding.dense for i in evidence_ids if i in self.points}

    def count(self) -> int:
        return len(self.points)


# --------------------------------------------------------------------------- models


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


def _bucket(token: str, size: int) -> tuple[int, float]:
    digest = hashlib.md5(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % size, 1.0 if digest[4] & 1 else -1.0


class HashEmbedder:
    """Deterministic feature-hashing embedder: same text, same vector, on every machine."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed(self, text: str, query: bool) -> Embedding:
        counts = Counter(_tokens(text))
        dense = [0.0] * self.dim
        for token, count in counts.items():
            index, sign = _bucket(token, self.dim)
            dense[index] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in dense)) or 1.0
        sparse = {int.from_bytes(hashlib.md5(t.encode("utf-8")).digest()[:4], "big"): float(c) for t, c in counts.items()}
        indices = sorted(sparse)
        return Embedding([v / norm for v in dense], indices, [1.0 if query else sparse[i] for i in indices])

    def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        return [self._embed(text, query=False) for text in texts]

    def embed_query(self, text: str) -> Embedding:
        return self._embed(text, query=True)


class OverlapReranker:
    """Deterministic reranker: the share of query words that the document contains."""

    def __init__(self) -> None:
        self.calls = 0

    def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        self.calls += 1
        wanted = set(_tokens(query))
        return [len(wanted & set(_tokens(doc))) / max(len(wanted), 1) for doc in documents]
