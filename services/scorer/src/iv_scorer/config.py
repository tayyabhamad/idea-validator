"""Scorer settings: which backend answers, and where the versioned files live."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings

BACKENDS = ("local", "hosted")


class ConfigError(ValueError):
    """A file the scorer needs is missing or holds a value it cannot use."""


def find_file(mounted_dir: str, repo_dir: str, name: str) -> Path:
    """The file in the mounted directory if present, otherwise the repository's own copy."""
    mounted = Path(mounted_dir) / name
    if mounted.is_file():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / repo_dir / name
        if candidate.is_file():
            return candidate
    raise ConfigError(f"{repo_dir}/{name} not found: set {repo_dir.upper()}_DIR")


def find_dirs(mounted_dir: str, repo_dir: str) -> list[Path]:
    """Directories to search, in order: the mounted one, then the repository's own."""
    found = [Path(mounted_dir)] if Path(mounted_dir).is_dir() else []
    found += [parent / repo_dir for parent in Path(__file__).resolve().parents if (parent / repo_dir).is_dir()]
    return found


@dataclass(frozen=True)
class ScorerConfig:
    backend: str = "hosted"  # "local" is the fine-tuned model on llama.cpp, "hosted" goes through the tool layer
    model: str = "scorer-lora@v1"  # recorded on every score the local model produces
    fallback_tier: str = "agent"  # tier of the hosted model, also used as the fallback
    temperature: float = 0.1
    max_tokens: int = 220  # the fine-tuned model's answer is short
    # The hosted model writes a longer reason and cites more ids: at 220 tokens half its answers
    # were cut off mid-string on the cluster and the dimension abstained.
    hosted_max_tokens: int = 400
    local_timeout_s: float = 40.0
    # model-server runs on CPU: answers asked at the same time share the cores and all get slow.
    # At most `local_slots` calls go to it at once; a call that waits longer than `local_queue_s`
    # for a slot goes to the hosted model at once instead of timing out later.
    local_slots: int = 2
    local_queue_s: float = 10.0


def parse_config(raw: dict[str, Any], backend_override: str = "") -> ScorerConfig:
    block = raw.get("scorer") or {}
    backend = (backend_override or str(block.get("backend", "hosted"))).strip().lower()
    if backend not in BACKENDS:
        raise ConfigError(f"scorer backend must be one of {BACKENDS}, not {backend!r}")
    return ScorerConfig(
        backend=backend,
        model=str(block.get("model", "scorer-lora@v1")),
        fallback_tier=str(block.get("fallback_tier", "agent")),
        local_slots=max(int(block.get("local_slots", 2)), 1),
        local_queue_s=max(float(block.get("local_queue_s", 10.0)), 0.0),
        hosted_max_tokens=max(int(block.get("hosted_max_tokens", 400)), 1),
    )


def load_config() -> ScorerConfig:
    """`config/models.yaml` gives the defaults. SCORER_BACKEND overrides the backend."""
    path = find_file(settings.config_dir, "config", "models.yaml")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return parse_config(raw, os.getenv("SCORER_BACKEND", ""))
