"""The four seams of the knowledge base: storage, vector index, embedder, reranker.

The service is written against these protocols. Production wires Postgres, Qdrant and
fastembed; unit tests wire the in-memory fakes in `iv_kb.memory`.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from ivcommon.schemas import IdeaCard, IngestionRun, KBStats, RawItem


@dataclass(frozen=True)
class Chunk:
    evidence_id: str  # "<card_id>#c<n>"
    card_id: str
    n: int
    text: str


@dataclass(frozen=True)
class Embedding:
    dense: list[float]
    sparse_indices: list[int] = field(default_factory=list)
    sparse_values: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class Point:
    """One chunk as the vector index stores it."""

    evidence_id: str
    card_id: str
    embedding: Embedding
    payload: dict[str, Any]  # card_id, evidence_id, source (list), kind, niche_id, published_ts


@dataclass(frozen=True)
class Filters:
    sources: tuple[str, ...] = ()
    niches: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    ts_from: int | None = None  # epoch seconds, inclusive
    ts_to: int | None = None


@dataclass(frozen=True)
class Hit:
    evidence_id: str
    card_id: str
    score: float


@dataclass(frozen=True)
class StoredRaw:
    item: RawItem
    fetched_at: datetime


class KBStatsFull(KBStats):
    """KBStats plus the coverage and freshness fields the brief asks for.

    Defined here because `ivcommon.schemas.KBStats` has no field for them (CONTRIBUTING, shared code).
    """

    by_kind: dict[str, int] = {}
    by_platform: dict[str, int] = {}  # cards that have at least one source on the platform
    multi_platform_cards: int = 0
    cards_with_niche: int = 0
    oldest_published_at: date | None = None
    pending_raw: int = 0
    last_ingestion_at: datetime | None = None


class Repository(Protocol):
    """Cards, their sources, chunks, raw items and ingestion runs (Postgres schema `kb`)."""

    def init(self) -> None: ...

    def ping(self) -> bool: ...

    def add_raw(self, items: Sequence[RawItem], fetched_at: datetime) -> tuple[int, int]:
        """Store raw items. Returns (accepted, queued): queued counts new or changed items only."""
        ...

    def pending_raw(self, limit: int) -> list[StoredRaw]: ...

    def mark_raw(self, source: str, external_id: str, status: str, card_id: str | None) -> None: ...

    def get_cards(self, card_ids: Iterable[str]) -> dict[str, IdeaCard]: ...

    def upsert_card(self, card: IdeaCard, canonical_key: str) -> None:
        """Insert or replace one card and add its sources (existing sources are kept)."""
        ...

    def list_cards(self, offset: int, limit: int, kind: str | None = None) -> tuple[list[IdeaCard], int]: ...

    def list_card_ids(self, offset: int, limit: int) -> tuple[list[str], int]: ...

    def iter_cards(self) -> Iterator[tuple[str, IdeaCard]]:
        """Every card with its canonical key, ordered by id (snapshot export)."""
        ...

    def set_niches(self, assignments: dict[str, str]) -> list[str]:
        """Set niche_id on the cards that exist. Returns the ids that were updated."""
        ...

    def replace_chunks(self, card_id: str, chunks: Sequence[Chunk]) -> list[str]:
        """Replace the chunks of one card. Returns evidence ids that no longer exist."""
        ...

    def get_chunks(self, evidence_ids: Iterable[str]) -> dict[str, Chunk]: ...

    def add_run(self, run: IngestionRun, started_at: datetime, finished_at: datetime) -> None: ...

    def stats(self) -> KBStatsFull: ...


class VectorIndex(Protocol):
    """Dense + sparse vectors per chunk with payload filters (Qdrant collection `chunks`)."""

    def init(self) -> None: ...

    def ping(self) -> bool: ...

    def upsert(self, points: Sequence[Point]) -> None: ...

    def delete(self, evidence_ids: Sequence[str]) -> None: ...

    def set_payload(self, card_ids: Sequence[str], payload: dict[str, Any]) -> None: ...

    def search(self, query: Embedding, filters: Filters, limit: int, prefetch_limit: int) -> list[Hit]:
        """Dense and sparse prefetch (the filter in each), fused with RRF."""
        ...

    def dense_vectors(self, evidence_ids: Sequence[str]) -> dict[str, list[float]]: ...

    def count(self) -> int: ...


class Embedder(Protocol):
    def embed_documents(self, texts: Sequence[str]) -> list[Embedding]: ...

    def embed_query(self, text: str) -> Embedding: ...


class Reranker(Protocol):
    def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        """One relevance score per document, higher is better."""
        ...
