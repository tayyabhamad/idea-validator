"""What the service reads from disk: `config/agentops.yaml` and the folders the registry lists."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """`agentops.yaml` is missing or holds a value the service cannot use."""


@dataclass(frozen=True)
class DriftThresholds:
    recent_runs: int = 200
    min_verdicts: int = 5
    freshness_max_days: float = 7.0
    card_count_drop: float = 0.10
    source_share_shift: float = 0.15
    niche_count_shift: float = 0.25
    niche_coverage_shift: float = 0.10
    verdict_share_shift: float = 0.20


@dataclass(frozen=True)
class OpsConfig:
    version: str = "o1"
    recent_runs: int = 20
    max_runs_in_memory: int = 2000
    refresh_seconds: int = 5
    drift: DriftThresholds = field(default_factory=DriftThresholds)


def find_dir(mounted_dir: str, repo_dir: str) -> Path | None:
    """The mounted folder if present, otherwise the repository's own copy (tests and local runs)."""
    mounted = Path(mounted_dir)
    if mounted.is_dir():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / repo_dir
        if candidate.is_dir() and (parent / "libs" / "common").is_dir():
            return candidate
    return None


def registry_dirs() -> dict[str, Path]:
    """The three folders whose files decide how the system behaves, by the kind of file they hold."""
    found = {
        "prompt": find_dir(settings.prompts_dir, "prompts"),
        "rubric": find_dir(settings.rubrics_dir, "rubrics"),
        "config": find_dir(settings.config_dir, "config"),
    }
    return {kind: path for kind, path in found.items() if path is not None}


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    section = raw.get(name) or {}
    if not isinstance(section, dict):
        raise ConfigError(f"agentops.yaml: '{name}' must be a mapping")
    return section


def parse_config(raw: Any) -> OpsConfig:
    if not isinstance(raw, dict):
        raise ConfigError("agentops.yaml must be a mapping")
    drift = _section(raw, "drift")
    known = {item.name: item.type for item in fields(DriftThresholds)}
    unknown = sorted(set(drift) - set(known))
    if unknown:
        raise ConfigError(f"agentops.yaml: unknown drift threshold(s): {', '.join(unknown)}")
    try:
        values: dict[str, Any] = {
            name: (int(value) if known[name] == "int" else float(value)) for name, value in drift.items()
        }
        thresholds = DriftThresholds(**values)
        summary, dashboard = _section(raw, "summary"), _section(raw, "dashboard")
        config = OpsConfig(
            version=str(raw.get("agentops_version") or "o1"),
            recent_runs=int(summary.get("recent_runs", 20)),
            max_runs_in_memory=int(summary.get("max_runs_in_memory", 2000)),
            refresh_seconds=int(dashboard.get("refresh_seconds", 5)),
            drift=thresholds,
        )
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"agentops.yaml: {exc}") from exc
    if min(config.recent_runs, config.max_runs_in_memory, config.refresh_seconds, thresholds.recent_runs) < 1:
        raise ConfigError("agentops.yaml: counts and the refresh interval must be at least 1")
    return config


def load_config() -> OpsConfig:
    folder = find_dir(settings.config_dir, "config")
    path = folder / "agentops.yaml" if folder is not None else None
    if path is None or not path.exists():
        return OpsConfig()  # the file is optional: the defaults above are the documented values
    return parse_config(yaml.safe_load(path.read_text(encoding="utf-8")))
