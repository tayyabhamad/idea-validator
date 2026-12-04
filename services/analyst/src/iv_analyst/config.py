"""Settings of the analyst, loaded from the ConfigMap file `analyst.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """A file is missing, or the settings file lacks a value."""


def find_file(mounted_dir: str, folder: str, relative: str) -> Path:
    """The mounted file if present, otherwise the copy in the repository (or baked into the image)."""
    mounted = Path(mounted_dir) / relative
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / folder / relative
        if candidate.exists():
            return candidate
    raise ConfigError(f"{folder}/{relative} not found")


@dataclass(frozen=True)
class AnalystConfig:
    version: str
    page_size: int
    max_cards: int
    seed: int
    k_min: int
    k_max: int
    n_init: int
    top_terms: int
    name_terms: int
    use_model_names: bool
    max_model_calls: int
    naming_concurrency: int
    window_months: int
    skip_partial_month: bool
    rising_min_slope: float
    rising_min_launches: int
    saturated_max_slope: float
    saturated_min_size: int
    saturated_size_factor: float
    gap_min_complaints: int
    gap_group_size: int
    gap_max_groups: int
    gap_supply_min_similarity: float
    gap_min_score: float
    gap_max_per_niche: int
    gap_max_evidence_ids: int
    match_kb_weight: float
    match_terms_weight: float
    match_search_top_k: int
    match_max_interests: int


def parse_config(raw: dict[str, Any]) -> AnalystConfig:
    try:
        kb, clustering, naming = raw["kb"], raw["clustering"], raw["naming"]
        trend, gaps, match = raw["trend"], raw["gaps"], raw["match"]
        config = AnalystConfig(
            version=str(raw["analyst_version"]),
            page_size=int(kb["page_size"]),
            max_cards=int(kb["max_cards"]),
            seed=int(clustering["seed"]),
            k_min=int(clustering["k_min"]),
            k_max=int(clustering["k_max"]),
            n_init=int(clustering["n_init"]),
            top_terms=int(naming["top_terms"]),
            name_terms=int(naming["name_terms"]),
            use_model_names=bool(naming["use_model"]),
            max_model_calls=int(naming["max_model_calls"]),
            naming_concurrency=int(naming["concurrency"]),
            window_months=int(trend["window_months"]),
            skip_partial_month=bool(trend["skip_partial_month"]),
            rising_min_slope=float(trend["rising_min_slope"]),
            rising_min_launches=int(trend["rising_min_launches"]),
            saturated_max_slope=float(trend["saturated_max_slope"]),
            saturated_min_size=int(trend["saturated_min_size"]),
            saturated_size_factor=float(trend["saturated_size_factor"]),
            gap_min_complaints=int(gaps["min_complaints"]),
            gap_group_size=int(gaps["group_size"]),
            gap_max_groups=int(gaps["max_groups"]),
            gap_supply_min_similarity=float(gaps["supply_min_similarity"]),
            gap_min_score=float(gaps["min_score"]),
            gap_max_per_niche=int(gaps["max_per_niche"]),
            gap_max_evidence_ids=int(gaps["max_evidence_ids"]),
            match_kb_weight=float(match["kb_weight"]),
            match_terms_weight=float(match["terms_weight"]),
            match_search_top_k=int(match["search_top_k"]),
            match_max_interests=int(match["max_interests"]),
        )
    except KeyError as exc:
        raise ConfigError(f"analyst settings are missing {exc}") from exc
    if not 1 <= config.k_min <= config.k_max:
        raise ConfigError("clustering needs 1 <= k_min <= k_max")
    if config.page_size < 1 or config.window_months < 2 or config.gap_group_size < 1:
        raise ConfigError("page_size and group_size must be positive and window_months at least 2")
    return config


def load_config(path: str | Path | None = None) -> AnalystConfig:
    file = Path(path) if path else find_file(settings.config_dir, "config", "analyst.yaml")
    return parse_config(yaml.safe_load(file.read_text(encoding="utf-8")))
