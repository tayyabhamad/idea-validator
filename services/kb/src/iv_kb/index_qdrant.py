"""Qdrant behind the VectorIndex interface.

Collection `chunks`: named dense vector (cosine) plus sparse vector `bm25` with the IDF modifier.
One point per chunk; the point id is a UUIDv5 of the evidence id, so upserts are idempotent.
Payload indexes are created right after the collection and before any ingest.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any

from .ingest import point_id_for
from .interfaces import Embedding, Filters, Hit, Point

DENSE = "dense"
SPARSE = "bm25"
UPSERT_BATCH = 128
PAYLOAD_INDEXES = {
    "card_id": "keyword",
    "source": "keyword",
    "kind": "keyword",
    "niche_id": "keyword",
    "published_ts": "integer",
}


class QdrantIndex:
    def __init__(self, url: str = "", *, collection: str = "chunks", dim: int = 384, client: Any = None) -> None:
        self.url = url
        self.collection = collection
        self.dim = dim
        self._client = client
        self._lock = threading.Lock()

    def client(self) -> Any:
        with self._lock:
            if self._client is None:
                from qdrant_client import QdrantClient

                self._client = QdrantClient(url=self.url, timeout=30)
            return self._client

    # ------------------------------------------------------------------ set-up
    def init(self) -> None:
        from qdrant_client import models

        client = self.client()
        if not client.collection_exists(self.collection):
            client.create_collection(
                collection_name=self.collection,
                vectors_config={DENSE: models.VectorParams(size=self.dim, distance=models.Distance.COSINE)},
                sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )
        for name, schema in PAYLOAD_INDEXES.items():
            client.create_payload_index(
                collection_name=self.collection, field_name=name, field_schema=models.PayloadSchemaType(schema)
            )

    def ping(self) -> bool:
        return bool(self.client().collection_exists(self.collection))

    # ------------------------------------------------------------------ writes
    def upsert(self, points: Sequence[Point]) -> None:
        from qdrant_client import models

        client = self.client()
        for start in range(0, len(points), UPSERT_BATCH):
            client.upsert(
                collection_name=self.collection,
                wait=True,
                points=[
                    models.PointStruct(
                        id=point_id_for(p.evidence_id),
                        vector={
                            DENSE: p.embedding.dense,
                            SPARSE: models.SparseVector(
                                indices=p.embedding.sparse_indices, values=p.embedding.sparse_values
                            ),
                        },
                        payload=p.payload,
                    )
                    for p in points[start : start + UPSERT_BATCH]
                ],
            )

    def delete(self, evidence_ids: Sequence[str]) -> None:
        from qdrant_client import models

        if evidence_ids:
            self.client().delete(
                collection_name=self.collection,
                wait=True,
                points_selector=models.PointIdsList(points=[point_id_for(i) for i in evidence_ids]),
            )

    def set_payload(self, card_ids: Sequence[str], payload: dict[str, Any]) -> None:
        from qdrant_client import models

        if card_ids:
            self.client().set_payload(
                collection_name=self.collection,
                wait=True,
                payload=payload,
                points=models.Filter(
                    must=[models.FieldCondition(key="card_id", match=models.MatchAny(any=list(card_ids)))]
                ),
            )

    # ------------------------------------------------------------------ reads
    @staticmethod
    def _filter(filters: Filters) -> Any:
        from qdrant_client import models

        must: list[Any] = []
        for key, values in (("source", filters.sources), ("niche_id", filters.niches), ("kind", filters.kinds)):
            if values:
                must.append(models.FieldCondition(key=key, match=models.MatchAny(any=list(values))))
        if filters.ts_from is not None or filters.ts_to is not None:
            must.append(
                models.FieldCondition(key="published_ts", range=models.Range(gte=filters.ts_from, lte=filters.ts_to))
            )
        return models.Filter(must=must) if must else None

    def search(self, query: Embedding, filters: Filters, limit: int, prefetch_limit: int) -> list[Hit]:
        from qdrant_client import models

        condition = self._filter(filters)  # the same filter goes into every prefetch
        prefetch = [models.Prefetch(query=query.dense, using=DENSE, filter=condition, limit=prefetch_limit)]
        if query.sparse_indices:
            prefetch.append(
                models.Prefetch(
                    query=models.SparseVector(indices=query.sparse_indices, values=query.sparse_values),
                    using=SPARSE,
                    filter=condition,
                    limit=prefetch_limit,
                )
            )
        result = self.client().query_points(
            collection_name=self.collection,
            prefetch=prefetch,
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=limit,
            with_payload=["card_id", "evidence_id"],
        )
        return [
            Hit(str(p.payload["evidence_id"]), str(p.payload["card_id"]), float(p.score))
            for p in result.points
            if p.payload
        ]

    def dense_vectors(self, evidence_ids: Sequence[str]) -> dict[str, list[float]]:
        if not evidence_ids:
            return {}
        records = self.client().retrieve(
            collection_name=self.collection,
            ids=[point_id_for(i) for i in evidence_ids],
            with_payload=["evidence_id"],
            with_vectors=[DENSE],
        )
        return {
            str(r.payload["evidence_id"]): [float(v) for v in r.vector[DENSE]]
            for r in records
            if r.payload and isinstance(r.vector, dict) and DENSE in r.vector
        }

    def count(self) -> int:
        return int(self.client().count(collection_name=self.collection, exact=True).count)
