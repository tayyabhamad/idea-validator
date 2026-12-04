"""CI quality gate for retrieval (architecture section 7).

Fails when Recall@10 (card level) is more than 0.05 below baseline.json, or when there are fewer
than 20 golden queries. The tests that need the fastembed models skip, with the reason, when the
models are not in the local cache. Set RETRIEVAL_GATE_DOWNLOAD=1 (CI) to download them instead;
then a model that cannot be loaded is a failure, not a skip.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent


def _load_run_eval() -> Any:
    """run_eval.py is a script next to this file, not a package module."""
    spec = importlib.util.spec_from_file_location("iv_retrieval_run_eval", HERE / "run_eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_eval = _load_run_eval()
ALLOW_DOWNLOAD = os.getenv("RETRIEVAL_GATE_DOWNLOAD", "") == "1"


@pytest.fixture(scope="module")
def baseline() -> dict[str, Any]:
    return json.loads(run_eval.BASELINE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def evaluated() -> tuple[Any, dict[str, Any]]:
    """The corpus indexed with the real models and every golden query run once."""
    try:
        kb = run_eval.build_kb(run_eval.load_corpus(), offline=not ALLOW_DOWNLOAD)
    except run_eval.ModelsUnavailable as exc:
        if ALLOW_DOWNLOAD:
            raise
        pytest.skip(
            f"retrieval gate skipped: the fastembed models are not in the local cache ({exc}). "
            "Run `python eval/retrieval/run_eval.py` once to download them, or set RETRIEVAL_GATE_DOWNLOAD=1."
        )
    return kb, run_eval.evaluate(kb, run_eval.load_golden())


# --------------------------------------------------------------------------- no model needed


def test_there_are_at_least_20_golden_queries() -> None:
    golden = run_eval.load_golden()
    assert len(golden) >= run_eval.MIN_QUERIES, f"only {len(golden)} golden queries"
    assert len({query.qid for query in golden}) == len(golden), "duplicate qid"


def test_every_expected_card_is_in_the_corpus() -> None:
    card_ids = {card.id for card in run_eval.load_corpus()}
    missing = {card_id for query in run_eval.load_golden() for card_id in query.expected_card_ids} - card_ids
    assert not missing, f"golden.jsonl expects cards that corpus.jsonl does not have: {sorted(missing)}"


def test_baseline_was_computed_on_this_corpus(baseline: dict[str, Any]) -> None:
    assert baseline["tolerance"] == run_eval.TOLERANCE
    assert baseline["corpus_sha256"] == run_eval.corpus_sha256(run_eval.load_corpus()), (
        "corpus.jsonl changed: run eval/retrieval/run_eval.py --update-baseline and review the new numbers"
    )
    assert baseline["queries"] == len(run_eval.load_golden()), "golden.jsonl changed: update the baseline"


def test_gate_arithmetic(baseline: dict[str, Any]) -> None:
    base = {"recall@10": 0.85, "tolerance": 0.05}
    assert run_eval.gate({"recall@10": 0.80, "queries": 20}, base) == []  # exactly one query worse: allowed
    assert len(run_eval.gate({"recall@10": 0.79, "queries": 20}, base)) == 1
    assert len(run_eval.gate({"recall@10": 0.90, "queries": 19}, base)) == 1
    assert run_eval.recall_at_k(["a", "b"], ["b", "c"]) == 0.5
    assert run_eval.reciprocal_rank(["a", "b"], ["b", "c"]) == 0.5
    assert run_eval.reciprocal_rank(["a"], ["z"]) == 0.0


# --------------------------------------------------------------------------- with the real models


def test_recall_at_10_is_not_more_than_0_05_below_baseline(
    evaluated: tuple[Any, dict[str, Any]], baseline: dict[str, Any]
) -> None:
    _, metrics = evaluated
    table = "\n".join(f"{row['qid']} recall={row['recall']:.2f} rr={row['rr']:.2f} {row['query']}"
                      for row in metrics["per_query"])
    print(f"\nRecall@10={metrics['recall@10']:.4f} MRR@10={metrics['mrr@10']:.4f} "
          f"(baseline {baseline['recall@10']:.4f} / {baseline['mrr@10']:.4f})\n{table}")
    assert run_eval.gate(metrics, baseline) == [], table


def test_every_returned_evidence_id_resolves_to_its_card(evaluated: tuple[Any, dict[str, Any]]) -> None:
    kb, metrics = evaluated
    evidence_ids = sorted({e for row in metrics["per_query"] for e in row["evidence_ids"]})
    lookup = kb.lookup(evidence_ids)
    assert lookup.missing == []
    assert all(item.card_id == evidence_id.split("#c")[0] for evidence_id, item in lookup.found.items())
