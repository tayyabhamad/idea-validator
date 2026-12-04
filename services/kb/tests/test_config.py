"""kb.yaml, the SQL file and the pieces of the real back ends that need no server."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from iv_kb.config import ConfigError, KBConfig, default_path, parse_config
from iv_kb.embed import build_models, cpu_budget
from iv_kb.index_qdrant import PAYLOAD_INDEXES
from iv_kb.repo_pg import SCHEMA_FILE, _dsn, _json


def test_repository_config_is_valid(config: KBConfig) -> None:
    assert default_path().name == "kb.yaml"
    assert (config.collection, config.dense_dim) == ("chunks", 384)
    assert (config.dense_model, config.sparse_model) == ("BAAI/bge-small-en-v1.5", "Qdrant/bm25")
    assert config.reranker_model == "Xenova/ms-marco-MiniLM-L-6-v2"
    assert (config.window_words, config.overlap_words) == (120, 20)
    assert config.min_product_cards == 1500 and config.freshness_max_age_days > 0
    assert "github.com" in config.shared_hosts and "fintech" in config.niche_lexicon


def test_broken_config_is_refused() -> None:
    raw = yaml.safe_load(default_path().read_text(encoding="utf-8"))
    with pytest.raises(ConfigError, match="overlap_words"):
        parse_config({**raw, "chunking": {**raw["chunking"], "overlap_words": 120}})
    with pytest.raises(ConfigError, match="missing 'job'"):
        parse_config({key: value for key, value in raw.items() if key != "job"})


def test_schema_file_creates_the_five_tables_idempotently() -> None:
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS kb\.(\w+)", sql)
    assert tables == ["cards", "card_sources", "chunks", "raw_items", "ingestion_runs"]
    creates = re.findall(r"^CREATE\b.*$", sql, flags=re.M)
    assert creates and all("IF NOT EXISTS" in line for line in creates)


def test_payload_indexes_cover_every_filter_field() -> None:
    assert set(PAYLOAD_INDEXES) == {"card_id", "source", "kind", "niche_id", "published_ts"}


def test_database_url_and_json_helpers() -> None:
    assert _dsn("postgresql+psycopg://iv:iv@postgres:5432/iv") == "postgresql://iv:iv@postgres:5432/iv"
    assert _dsn("postgresql://iv:iv@postgres:5432/iv") == "postgresql://iv:iv@postgres:5432/iv"
    assert _json({"text": "a\x00b"}) == '{"text": "ab"}'


def test_models_load_lazily(config: KBConfig) -> None:
    embedder, reranker = build_models(config)
    assert embedder._dense is None and reranker._encoder is None  # nothing is loaded or downloaded yet
    assert embedder.embed_documents([]) == [] and reranker.rerank("q", []) == []
    assert embedder._dense is None


def test_model_calls_run_one_at_a_time_in_small_batches(config: KBConfig) -> None:
    """Ten searches at once must not mean ten cross-encoder calls at once: that took the pod past its memory."""
    import threading
    import time

    class Encoder:
        def __init__(self) -> None:
            self.running = 0
            self.most_at_once = 0
            self.batch_sizes: list[int] = []
            self._count = threading.Lock()

        def rerank(self, query: str, documents: list[str], batch_size: int = 64) -> list[float]:
            with self._count:
                self.running += 1
                self.most_at_once = max(self.most_at_once, self.running)
                self.batch_sizes.append(batch_size)
            time.sleep(0.02)
            with self._count:
                self.running -= 1
            return [float(len(document)) for document in documents]

    assert config.rerank_batch == 8
    _, reranker = build_models(config)
    encoder = Encoder()
    reranker._encoder = encoder
    results: list[list[float]] = []
    threads = [threading.Thread(target=lambda: results.append(reranker.rerank("q", ["a", "bb", "ccc"]))) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [[1.0, 2.0, 3.0]] * 6
    assert encoder.most_at_once == 1
    assert set(encoder.batch_sizes) == {config.rerank_batch}

    raw = yaml.safe_load(default_path().read_text(encoding="utf-8"))
    search = {key: value for key, value in raw["search"].items() if key != "rerank_batch"}
    assert parse_config({**raw, "search": search}).rerank_batch == 8  # an older kb.yaml still loads
    with pytest.raises(ConfigError, match="must be positive"):
        parse_config({**raw, "search": {**raw["search"], "rerank_batch": 0}})


def test_model_threads_follow_the_container_cpu_limit(tmp_path: Path) -> None:
    quota = tmp_path / "cpu.max"
    quota.write_text("200000 100000", encoding="ascii")
    assert cpu_budget(quota) == 2
    quota.write_text("50000 100000", encoding="ascii")
    assert cpu_budget(quota) == 1  # never zero
    quota.write_text("max 100000", encoding="ascii")
    assert cpu_budget(quota) == cpu_budget(tmp_path / "missing") >= 1  # no limit: the machine's count


def test_service_module_imports_without_touching_a_back_end() -> None:
    import iv_kb.main as main

    assert main.app.state.runtime._kb is None  # Postgres, Qdrant and the models are created on first use
    assert Path(main.__file__).with_name("schema.sql").exists()
