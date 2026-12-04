"""Settings of the knowledge base, loaded from the ConfigMap file `kb.yaml`."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    """kb.yaml is missing or breaks an invariant."""


@dataclass(frozen=True)
class KBConfig:
    version: str
    collection: str
    # models
    dense_model: str
    dense_dim: int
    sparse_model: str
    reranker_model: str
    # search
    prefetch_limit: int
    rerank_candidates: int
    rerank_batch: int
    max_chunks_per_card: int
    cache_ttl_s: int
    # chunking
    window_words: int
    overlap_words: int
    max_windows: int
    max_text_chars: int
    # ingestion
    batch_limit: int
    embed_batch: int
    max_tags: int
    ignore_tags: frozenset[str]
    # ingestion job
    freshness_max_age_days: float
    min_product_cards: int
    job_max_rounds: int
    job_timeout_s: float
    # deduplication
    homepage_fields: tuple[str, ...]
    strip_subdomains: tuple[str, ...]
    shared_hosts: frozenset[str]
    tracking_params: frozenset[str]
    niche_lexicon: dict[str, tuple[str, ...]]


def default_path() -> Path:
    """The mounted ConfigMap if present, otherwise the repository's (or the image's) own copy."""
    mounted = Path(os.getenv("CONFIG_DIR", "/config")) / "kb.yaml"
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "kb.yaml"
        if candidate.exists():
            return candidate
    raise ConfigError("kb.yaml not found: set CONFIG_DIR")


def parse_config(raw: dict[str, Any]) -> KBConfig:
    try:
        models, search, chunking = raw["models"], raw["search"], raw["chunking"]
        ingestion, job, dedupe = raw["ingestion"], raw["job"], raw["dedupe"]
        config = KBConfig(
            version=str(raw["kb_version"]),
            collection=str(raw.get("collection", "chunks")),
            dense_model=str(models["dense"]),
            dense_dim=int(models["dense_dim"]),
            sparse_model=str(models["sparse"]),
            reranker_model=str(models["reranker"]),
            prefetch_limit=int(search["prefetch_limit"]),
            rerank_candidates=int(search["rerank_candidates"]),
            rerank_batch=int(search.get("rerank_batch", 8)),
            max_chunks_per_card=int(search["max_chunks_per_card"]),
            cache_ttl_s=int(search["cache_ttl_s"]),
            window_words=int(chunking["window_words"]),
            overlap_words=int(chunking["overlap_words"]),
            max_windows=int(chunking["max_windows"]),
            max_text_chars=int(chunking["max_text_chars"]),
            batch_limit=int(ingestion["batch_limit"]),
            embed_batch=int(ingestion["embed_batch"]),
            max_tags=int(ingestion["max_tags"]),
            ignore_tags=frozenset(str(tag).lower() for tag in ingestion.get("ignore_tags", [])),
            freshness_max_age_days=float(job["freshness_max_age_days"]),
            min_product_cards=int(job["min_product_cards"]),
            job_max_rounds=int(job["max_rounds"]),
            job_timeout_s=float(job["request_timeout_s"]),
            homepage_fields=tuple(str(f) for f in dedupe["homepage_fields"]),
            strip_subdomains=tuple(str(s).lower() for s in dedupe.get("strip_subdomains", ["www"])),
            shared_hosts=frozenset(str(h).lower() for h in dedupe["shared_hosts"]),
            tracking_params=frozenset(str(p).lower() for p in dedupe.get("tracking_params", [])),
            niche_lexicon={
                str(tag): tuple(str(term).lower() for term in terms)
                for tag, terms in (raw.get("niche_lexicon") or {}).items()
            },
        )
    except KeyError as exc:
        raise ConfigError(f"kb.yaml is missing {exc}") from exc
    if not 0 <= config.overlap_words < config.window_words:
        raise ConfigError("chunking must satisfy 0 <= overlap_words < window_words")
    limits = (config.prefetch_limit, config.rerank_candidates, config.rerank_batch, config.max_chunks_per_card, config.batch_limit)
    if min(limits) < 1:
        raise ConfigError("search limits and ingestion.batch_limit must be positive")
    if config.dense_dim < 1 or config.max_windows < 0 or config.job_max_rounds < 1:
        raise ConfigError("models.dense_dim and job.max_rounds must be positive")
    return config


def load_config(path: str | Path | None = None) -> KBConfig:
    file = Path(path) if path else default_path()
    return parse_config(yaml.safe_load(file.read_text(encoding="utf-8")))
