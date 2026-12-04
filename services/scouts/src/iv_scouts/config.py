"""Limits and tunables of the scouts, read from `scouts.yaml`."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """scouts.yaml is missing or has a wrong value."""


def config_path(name: str = "scouts.yaml") -> Path:
    """The mounted ConfigMap file if present, otherwise the repository's own config file."""
    mounted = Path(settings.config_dir) / name
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / name
        if candidate.exists():
            return candidate
    raise ConfigError(f"{name} not found: set CONFIG_DIR")


@dataclass(frozen=True)
class ScoutsConfig:
    version: str = "s0"
    # CronJob runs
    months: int = 24
    batch_size: int = 200
    source_timeout_s: float = 1800.0
    max_consecutive_errors: int = 3
    ingest: bool = True
    # POST /scout
    on_demand_sources: tuple[str, ...] = ("hn", "github")
    on_demand_max_pages: int = 6
    on_demand_months: int = 24
    on_demand_timeout_s: float = 60.0
    # calls to the tool layer
    tools_timeout_s: float = 60.0
    tools_retries: int = 1
    rate_limit_wait_s: float = 3.0
    rate_limit_retries: int = 4
    # calls to the knowledge base
    kb_timeout_s: float = 60.0
    kb_retries: int = 1
    ingest_timeout_s: float = 900.0
    shared_hosts: frozenset[str] = frozenset()
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)

    def source(self, name: str) -> dict[str, Any]:
        if name not in self.sources:
            raise ConfigError(f"scouts.yaml has no settings for source {name!r}")
        return self.sources[name]


def parse_config(raw: dict[str, Any]) -> ScoutsConfig:
    run, on_demand = raw.get("run") or {}, raw.get("on_demand") or {}
    tools, kb = raw.get("tools") or {}, raw.get("kb") or {}
    try:
        config = ScoutsConfig(
            version=str(raw.get("scouts_version", "s0")),
            months=int(run.get("months", 24)),
            batch_size=int(run.get("batch_size", 200)),
            source_timeout_s=float(run.get("source_timeout_s", 1800)),
            max_consecutive_errors=int(run.get("max_consecutive_errors", 3)),
            ingest=bool(run.get("ingest", True)),
            on_demand_sources=tuple(str(s) for s in on_demand.get("sources", ["hn", "github"])),
            on_demand_max_pages=int(on_demand.get("max_pages", 6)),
            on_demand_months=int(on_demand.get("months", 24)),
            on_demand_timeout_s=float(on_demand.get("source_timeout_s", 60)),
            tools_timeout_s=float(tools.get("timeout_s", 60)),
            tools_retries=int(tools.get("retries", 1)),
            rate_limit_wait_s=float(tools.get("rate_limit_wait_s", 3)),
            rate_limit_retries=int(tools.get("rate_limit_retries", 4)),
            kb_timeout_s=float(kb.get("timeout_s", 60)),
            kb_retries=int(kb.get("retries", 1)),
            ingest_timeout_s=float(kb.get("ingest_timeout_s", 900)),
            shared_hosts=frozenset(str(h).lower() for h in raw.get("shared_hosts") or []),
            sources={str(name): dict(row or {}) for name, row in (raw.get("sources") or {}).items()},
        )
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"scouts.yaml has a wrong value: {exc}") from exc
    if config.months < 0 or config.batch_size < 1 or config.max_consecutive_errors < 1:
        raise ConfigError("run.months, run.batch_size and run.max_consecutive_errors must be positive")
    return config


def load_config(path: str | Path | None = None) -> ScoutsConfig:
    file = Path(path) if path else config_path()
    raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError("scouts.yaml is not a mapping")
    return parse_config(raw)
