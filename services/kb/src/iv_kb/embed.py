"""fastembed models behind the Embedder and Reranker interfaces (ONNX Runtime, CPU, no PyTorch).

Models load lazily on first use. The image downloads them at build time into
FASTEMBED_CACHE_PATH (`python -m iv_kb.embed`), so a pod needs no internet.

One model call at a time. Searches arrive in bursts (one run asks about ten at once), and each
call to the cross-encoder holds its whole batch in memory: run side by side they took the pod past
its memory limit (OOM, 2026-12-05). So every model has a lock around inference, and the reranker
works through its candidates in small batches. Qdrant and Postgres calls are not behind the lock.

ONNX Runtime sizes its thread pool from the machine's CPU count. In a pod with a CPU limit that is
more threads than the limit lets run, and they are throttled: a rerank of 30 passages took 1.9 s
with the default pool and 1.5 s with as many threads as the limit (measured 2026-12-05). So the
models get `cpu_budget()` threads.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .config import KBConfig, load_config
from .interfaces import Embedding

CPU_QUOTA_FILE = Path("/sys/fs/cgroup/cpu.max")  # cgroup v2: "<quota> <period>" or "max <period>"


def cpu_budget(quota_file: Path = CPU_QUOTA_FILE) -> int:
    """CPUs this process may really use: the container's limit when it has one, else the machine's count."""
    try:
        quota, period = quota_file.read_text(encoding="ascii").split()[:2]
        if quota != "max" and int(period) > 0:
            return max(1, round(int(quota) / int(period)))
    except (OSError, ValueError):
        pass
    return max(1, os.cpu_count() or 1)


class FastEmbedEmbedder:
    """Dense `BAAI/bge-small-en-v1.5` plus sparse `Qdrant/bm25` (IDF is applied by Qdrant)."""

    def __init__(self, dense_model: str, sparse_model: str, *, local_files_only: bool = False) -> None:
        self.dense_model = dense_model
        self.sparse_model = sparse_model
        self.local_files_only = local_files_only
        self._dense: Any = None
        self._sparse: Any = None
        self._lock = threading.Lock()
        self._run = threading.Lock()  # one embedding call at a time

    def load(self) -> None:
        with self._lock:
            if self._dense is None:
                from fastembed import SparseTextEmbedding, TextEmbedding

                options: dict[str, Any] = {"threads": cpu_budget()}
                if self.local_files_only:
                    options["local_files_only"] = True
                sparse = SparseTextEmbedding(model_name=self.sparse_model, **options)
                self._dense = TextEmbedding(model_name=self.dense_model, **options)
                self._sparse = sparse

    def _pair(self, dense: Any, sparse: Any) -> Embedding:
        return Embedding(
            [float(v) for v in dense],
            [int(i) for i in sparse.indices],
            [float(v) for v in sparse.values],
        )

    def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        if not texts:
            return []
        self.load()
        documents = list(texts)
        with self._run:
            return [
                self._pair(dense, sparse)
                for dense, sparse in zip(self._dense.embed(documents), self._sparse.embed(documents), strict=True)
            ]

    def embed_query(self, text: str) -> Embedding:
        self.load()
        with self._run:
            return self._pair(next(iter(self._dense.query_embed(text))), next(iter(self._sparse.query_embed(text))))


class FastEmbedReranker:
    """Cross-encoder `Xenova/ms-marco-MiniLM-L-6-v2`."""

    def __init__(self, model: str, *, batch_size: int = 8, local_files_only: bool = False) -> None:
        self.model = model
        self.batch_size = max(1, batch_size)
        self.local_files_only = local_files_only
        self._encoder: Any = None
        self._lock = threading.Lock()
        self._run = threading.Lock()  # one rerank at a time

    def load(self) -> None:
        with self._lock:
            if self._encoder is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                options: dict[str, Any] = {"threads": cpu_budget()}
                if self.local_files_only:
                    options["local_files_only"] = True
                self._encoder = TextCrossEncoder(model_name=self.model, **options)

    def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        if not documents:
            return []
        self.load()
        with self._run:
            return [float(score) for score in self._encoder.rerank(query, list(documents), batch_size=self.batch_size)]


def build_models(config: KBConfig, *, local_files_only: bool = False) -> tuple[FastEmbedEmbedder, FastEmbedReranker]:
    return (
        FastEmbedEmbedder(config.dense_model, config.sparse_model, local_files_only=local_files_only),
        FastEmbedReranker(config.reranker_model, batch_size=config.rerank_batch, local_files_only=local_files_only),
    )


def main() -> None:
    """Download the three models named in kb.yaml into the fastembed cache (image build step)."""
    config = load_config()
    embedder, reranker = build_models(config)
    embedder.load()
    reranker.load()
    print(f"models ready: {config.dense_model}, {config.sparse_model}, {config.reranker_model}")


if __name__ == "__main__":
    main()
