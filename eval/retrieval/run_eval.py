"""Retrieval evaluation: Recall@10 at card level and MRR@10 on the hand-written golden queries.

    .venv/Scripts/python.exe eval/retrieval/run_eval.py                     # print and write the metrics
    .venv/Scripts/python.exe eval/retrieval/run_eval.py --update-baseline   # also rewrite baseline.json
    .venv/Scripts/python.exe eval/retrieval/run_eval.py --ablation          # dense, BM25, fused, fused + rerank

The frozen corpus is indexed in memory (Qdrant local mode) with the real fastembed models, then
every golden query goes through the same search code the service runs. No server, no model call
other than the three local ONNX models. The first run downloads those models (about 160 MB).

corpus.jsonl holds 600 real cards frozen from the knowledge-base snapshot of 2026-12-05
(`make_corpus.py --snapshot data/kb/cards.jsonl.gz --size 600`): every expected card, the near misses
listed for each query (look-alike cards kept on purpose as hard negatives) and a fixed random sample.
After a new snapshot, check that the expected cards still exist and rerun with --update-baseline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import warnings
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _path in (ROOT / "libs" / "common", ROOT / "services" / "kb" / "src"):
    if str(_path) not in sys.path:  # run as a script, outside pytest
        sys.path.insert(0, str(_path))

from iv_kb.config import load_config  # noqa: E402
from iv_kb.embed import build_models  # noqa: E402
from iv_kb.index_qdrant import QdrantIndex  # noqa: E402
from iv_kb.kb import KnowledgeBase  # noqa: E402
from iv_kb.memory import MemoryRepository  # noqa: E402
from pydantic import Field  # noqa: E402

from ivcommon.schemas import IdeaCard, Model, SearchFilters, SearchRequest  # noqa: E402

CORPUS = HERE / "corpus.jsonl"
GOLDEN = HERE / "golden.jsonl"
BASELINE = HERE / "baseline.json"
METRICS = HERE / "metrics.json"
K = 10
TOLERANCE = 0.05  # one query out of twenty
MIN_QUERIES = 20


class ModelsUnavailable(RuntimeError):
    """The fastembed models could not be loaded (not cached and no download allowed, or no network)."""


class GoldenQuery(Model):
    qid: str
    query: str = Field(min_length=1)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    expected_card_ids: list[str] = Field(min_length=1)
    near_miss_card_ids: list[str] = Field(default_factory=list)  # kept in the corpus as hard negatives
    type: str = ""
    note: str = ""


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_corpus(path: Path = CORPUS) -> list[IdeaCard]:
    return [IdeaCard.model_validate(row) for row in _lines(path)]


def load_golden(path: Path = GOLDEN) -> list[GoldenQuery]:
    return [GoldenQuery.model_validate(row) for row in _lines(path)]


def is_placeholder(path: Path = CORPUS) -> bool:
    return any(row.get("placeholder") for row in _lines(path))


def corpus_sha256(cards: list[IdeaCard]) -> str:
    """Hash of the cards, not of the file bytes, so line endings do not change it."""
    canonical = "\n".join(json.dumps(card.model_dump(mode="json"), sort_keys=True) for card in cards)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_kb(cards: list[IdeaCard], *, offline: bool = False) -> KnowledgeBase:
    """Index the corpus in memory with the real models. Raises ModelsUnavailable when they cannot be loaded."""
    from qdrant_client import QdrantClient

    config = load_config()
    embedder, reranker = build_models(config, local_files_only=offline)
    try:
        embedder.load()
        reranker.load()
    except Exception as exc:
        raise ModelsUnavailable(f"{type(exc).__name__}: {str(exc)[:300]}") from exc
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # local mode warns that payload indexes have no effect
        index = QdrantIndex(client=QdrantClient(":memory:"), collection=config.collection, dim=config.dense_dim)
        kb = KnowledgeBase(MemoryRepository(), index, embedder, reranker, config)
        kb.start()
    kb.import_cards([(card.id, card) for card in cards])
    return kb


ABLATION = ("dense", "bm25", "fused", "fused+rerank")


def one_leg_search(index: Any, leg: str) -> Any:
    """A replacement for QdrantIndex.search that asks one leg only (dense or bm25), without fusion."""
    from iv_kb.index_qdrant import DENSE, SPARSE
    from iv_kb.interfaces import Hit
    from qdrant_client import models

    def search(query: Any, filters: Any, limit: int, prefetch_limit: int) -> list[Any]:
        vector = query.dense if leg == "dense" else models.SparseVector(indices=query.sparse_indices, values=query.sparse_values)
        result = index.client().query_points(
            collection_name=index.collection, query=vector, using=DENSE if leg == "dense" else SPARSE,
            query_filter=index._filter(filters), limit=limit, with_payload=["card_id", "evidence_id"],
        )
        return [Hit(str(p.payload["evidence_id"]), str(p.payload["card_id"]), float(p.score)) for p in result.points if p.payload]

    return search


def ablation(kb: KnowledgeBase, golden: list[GoldenQuery], k: int = K) -> dict[str, dict[str, float]]:
    """Recall@k and MRR@k of each stage of the search alone, on the same corpus and queries."""
    fused = kb.index.search
    table: dict[str, dict[str, float]] = {}
    try:
        for mode in ABLATION:
            kb.index.search = one_leg_search(kb.index, mode) if mode in ("dense", "bm25") else fused  # type: ignore[method-assign]
            rows = [ranked_cards(kb, query, k, rerank=mode == "fused+rerank")[0] for query in golden]
            count = max(len(rows), 1)
            table[mode] = {
                f"recall@{k}": round(sum(recall_at_k(r, q.expected_card_ids) for r, q in zip(rows, golden, strict=True)) / count, 4),
                f"mrr@{k}": round(sum(reciprocal_rank(r, q.expected_card_ids) for r, q in zip(rows, golden, strict=True)) / count, 4),
            }
    finally:
        kb.index.search = fused  # type: ignore[method-assign]
    return table


def ranked_cards(kb: KnowledgeBase, query: GoldenQuery, k: int = K, *, rerank: bool = True) -> tuple[list[str], list[str]]:
    """Card ids of the top-k chunks, de-duplicated in rank order, and the evidence ids behind them."""
    response = kb.search(SearchRequest(query=query.query, top_k=k, filters=query.filters, rerank=rerank))
    return list(dict.fromkeys(item.card_id for item in response.items)), [i.evidence_id for i in response.items]


def recall_at_k(ranked: list[str], expected: list[str]) -> float:
    """Share of the expected cards that are in the result (not the yes/no Success@k)."""
    return len(set(ranked) & set(expected)) / len(set(expected))


def reciprocal_rank(ranked: list[str], expected: list[str]) -> float:
    return next((1.0 / rank for rank, card_id in enumerate(ranked, start=1) if card_id in expected), 0.0)


def evaluate(kb: KnowledgeBase, golden: list[GoldenQuery], k: int = K) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for query in golden:
        ranked, evidence_ids = ranked_cards(kb, query, k)
        rows.append({
            "qid": query.qid, "type": query.type, "query": query.query,
            "recall": round(recall_at_k(ranked, query.expected_card_ids), 4),
            "rr": round(reciprocal_rank(ranked, query.expected_card_ids), 4),
            "expected": query.expected_card_ids, "ranked": ranked, "evidence_ids": evidence_ids,
        })
    count = max(len(rows), 1)
    return {
        f"recall@{k}": round(sum(row["recall"] for row in rows) / count, 4),
        f"mrr@{k}": round(sum(row["rr"] for row in rows) / count, 4),
        "queries": len(rows),
        "embedding_model": kb.config.dense_model,
        "sparse_model": kb.config.sparse_model,
        "reranker": kb.config.reranker_model,
        "per_query": rows,
    }


def gate(metrics: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Reasons the quality gate fails. Empty when it passes."""
    problems = []
    if metrics["queries"] < MIN_QUERIES:
        problems.append(f"only {metrics['queries']} golden queries, at least {MIN_QUERIES} are required")
    floor = baseline[f"recall@{K}"] - baseline.get("tolerance", TOLERANCE)
    if metrics[f"recall@{K}"] < floor - 1e-9:
        problems.append(f"Recall@{K} {metrics[f'recall@{K}']:.4f} is below baseline "
                        f"{baseline[f'recall@{K}']:.4f} - {baseline.get('tolerance', TOLERANCE)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update-baseline", action="store_true", help="rewrite baseline.json with this run")
    parser.add_argument("--offline", action="store_true", help="never download a model, fail if one is missing")
    parser.add_argument("--out", type=Path, default=METRICS, help="where to write the metrics (JSON)")
    parser.add_argument("--ablation", action="store_true", help="also measure dense only, BM25 only and fusion without rerank")
    args = parser.parse_args(argv)

    cards, golden = load_corpus(), load_golden()
    try:
        kb = build_kb(cards, offline=args.offline)
    except ModelsUnavailable as exc:
        print(f"cannot load the fastembed models: {exc}", file=sys.stderr)
        return 2
    metrics = evaluate(kb, golden)
    metrics.update(corpus_cards=len(cards), corpus_sha256=corpus_sha256(cards), placeholder_corpus=is_placeholder())
    if args.ablation:
        metrics["ablation"] = ablation(kb, golden)

    print(f"{'qid':5} {'type':10} {'recall':>6} {'rr':>6}  query")
    for row in metrics["per_query"]:
        print(f"{row['qid']:5} {row['type']:10} {row['recall']:6.2f} {row['rr']:6.2f}  {row['query'][:70]}")
    print(f"\nRecall@{K} (card level) = {metrics[f'recall@{K}']:.4f}   MRR@{K} = {metrics[f'mrr@{K}']:.4f}   "
          f"queries = {metrics['queries']}   corpus = {len(cards)} cards"
          + ("   [PLACEHOLDER corpus]" if metrics["placeholder_corpus"] else ""))
    for mode, numbers in metrics.get("ablation", {}).items():
        print(f"  {mode:13} Recall@{K} = {numbers[f'recall@{K}']:.4f}   MRR@{K} = {numbers[f'mrr@{K}']:.4f}")
    args.out.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    if args.update_baseline:
        baseline = {key: metrics[key] for key in (f"recall@{K}", f"mrr@{K}", "queries", "embedding_model",
                                                 "sparse_model", "reranker", "corpus_cards", "corpus_sha256",
                                                 "placeholder_corpus")}
        baseline["tolerance"] = TOLERANCE
        BASELINE.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        print(f"baseline written to {BASELINE}")
        return 0
    problems = gate(metrics, json.loads(BASELINE.read_text(encoding="utf-8")))
    for problem in problems:
        print(f"GATE FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
