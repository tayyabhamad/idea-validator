"""Where the versioned files live (config, rubrics, prompts) and how they are read."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """A file the validators need is missing or holds a value they cannot use."""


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


@lru_cache(maxsize=16)
def load_yaml(name: str) -> dict[str, Any]:
    """One file from the config directory, for example `validators.yaml`. Read once."""
    raw = yaml.safe_load(find_file(settings.config_dir, "config", name).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError(f"{name} is not a mapping")
    return raw


def validator_settings() -> dict[str, Any]:
    return load_yaml("validators.yaml")


@lru_cache(maxsize=16)
def load_prompt(name: str) -> str:
    """A prompt file by name and version, for example `components@v1`."""
    return find_file(settings.prompts_dir, "prompts", f"validators/{name}.md").read_text(encoding="utf-8").strip()
