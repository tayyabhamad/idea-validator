"""The knowledge base as one object: the four interfaces wired together. All methods are synchronous."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from ivcommon.schemas import (
    CardLookupResponse,
    IdeaCard,
    IngestionRun,
    RawItem,
    SearchRequest,
    SearchResponse,
)
from ivcommon.settings import settings

from . import ingest, search
from .config import KBConfig, load_config
from .interfaces import Embedder, KBStatsFull, Repository, Reranker, VectorIndex

VERSION_KEY = "kb:index_version"  # Redis counter, part of every search cache key


class KnowledgeBase:
    def __init__(
        self, repo: Repository, index: VectorIndex, embedder: Embedder, reranker: Reranker, config: KBConfig
    ) -> None:
        self.repo = repo
        self.index = index
        self.embedder = embedder
        self.reranker = reranker
        self.config = config
        self._started = False
        self._start_lock = threading.Lock()

    @classmethod
    def from_settings(cls, config: KBConfig | None = None) -> KnowledgeBase:
        """Postgres, Qdrant and fastembed. Nothing connects or loads until first use."""
        from .embed import build_models
        from .index_qdrant import QdrantIndex
        from .repo_pg import PgRepository

        config = config or load_config()
        embedder, reranker = build_models(config)
        return cls(
            PgRepository(settings.database_url),
            QdrantIndex(settings.qdrant_url, collection=config.collection, dim=config.dense_dim),
            embedder,
            reranker,
            config,
        )

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        """Create the schema, the collection and its payload indexes. Idempotent."""
        with self._start_lock:
            if not self._started:
                self.repo.init()
                self.index.init()
                self._started = True

    def ready(self) -> bool:
        self.start()
        return self.repo.ping() and self.index.ping()

    # ------------------------------------------------------------------ writes
    def add_raw(self, items: Sequence[RawItem]) -> tuple[int, int]:
        clean = [
            RawItem.model_validate_json(dumped.replace("\\u0000", "")) if "\\u0000" in dumped else item
            for item, dumped in ((item, item.model_dump_json()) for item in items)
        ]
        return self.repo.add_raw(clean, datetime.now(UTC))

    def ingest(self, limit: int | None = None) -> IngestionRun:
        return ingest.run_ingestion(self.repo, self.index, self.embedder, self.config, limit)

    def import_cards(self, cards: Sequence[tuple[str, IdeaCard]]) -> int:
        """Store (canonical key, card) pairs and build their chunks and vectors. Returns the chunk count."""
        for key, card in cards:
            self.repo.upsert_card(card, key)
        stored = self.repo.get_cards(card.id for _, card in cards)
        return ingest.index_cards(self.repo, self.index, self.embedder, self.config, [stored[i] for i in sorted(stored)])

    def set_niches(self, assignments: dict[str, str]) -> int:
        updated = self.repo.set_niches(assignments)
        by_niche: dict[str, list[str]] = {}
        for card_id in updated:
            by_niche.setdefault(assignments[card_id], []).append(card_id)
        for niche_id, card_ids in by_niche.items():
            self.index.set_payload(card_ids, {"niche_id": niche_id})
        return len(updated)

    # ------------------------------------------------------------------ reads
    def search(self, request: SearchRequest) -> SearchResponse:
        return search.search(self.repo, self.index, self.embedder, self.reranker, self.config, request)

    def lookup(self, ids: Sequence[str]) -> CardLookupResponse:
        return search.lookup(self.repo, ids)

    def card(self, card_id: str) -> IdeaCard | None:
        return self.repo.get_cards([card_id]).get(card_id)

    def cards(self, offset: int, limit: int, kind: str | None = None) -> dict[str, Any]:
        items, total = self.repo.list_cards(offset, limit, kind)
        return {"items": [card.model_dump(mode="json") for card in items], "total": total}

    def vectors(self, offset: int, limit: int) -> dict[str, Any]:
        """The c0 vector of each card (name + summary + problem), for clustering."""
        card_ids, total = self.repo.list_card_ids(offset, limit)
        vectors = self.index.dense_vectors([ingest.evidence_id_for(card_id, 0) for card_id in card_ids])
        items = [
            {"card_id": card_id, "vector": vectors[ingest.evidence_id_for(card_id, 0)]}
            for card_id in card_ids
            if ingest.evidence_id_for(card_id, 0) in vectors
        ]
        return {"items": items, "total": total}

    def stats(self) -> KBStatsFull:
        return self.repo.stats()
