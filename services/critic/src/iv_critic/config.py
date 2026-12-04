"""Settings of the critic, loaded from the ConfigMap file `critic.yaml`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """A file is missing, or the settings file lacks a value or holds a bad pattern."""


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
class InputLimit:
    min_chars: int
    max_chars: int
    min_words: int


@dataclass(frozen=True)
class CriticConfig:
    version: str
    concurrency: int
    max_quote_chars: int
    max_reason_chars: int
    low_overlap: float
    limits: dict[str, InputLimit]
    min_letter_ratio: float
    min_wordlike_ratio: float
    min_distinct_ratio: float
    max_word_chars: int
    replacement: str
    patterns: tuple[tuple[str, re.Pattern[str]], ...]


def parse_config(raw: dict[str, Any]) -> CriticConfig:
    try:
        check, rail = raw["check"], raw["input"]
        nonsense = rail["nonsense"]
        config = CriticConfig(
            version=str(raw["critic_version"]),
            concurrency=int(check["concurrency"]),
            max_quote_chars=int(check["max_quote_chars"]),
            max_reason_chars=int(check["max_reason_chars"]),
            low_overlap=float(check["low_overlap"]),
            limits={
                kind: InputLimit(int(row["min_chars"]), int(row["max_chars"]), int(row["min_words"]))
                for kind, row in rail["limits"].items()
            },
            min_letter_ratio=float(nonsense["min_letter_ratio"]),
            min_wordlike_ratio=float(nonsense["min_wordlike_ratio"]),
            min_distinct_ratio=float(nonsense["min_distinct_ratio"]),
            max_word_chars=int(nonsense["max_word_chars"]),
            replacement=str(rail["replacement"]),
            patterns=tuple(
                (str(row["name"]), re.compile(str(row["regex"]), re.IGNORECASE | re.MULTILINE)) for row in rail["patterns"]
            ),
        )
    except KeyError as exc:
        raise ConfigError(f"critic settings are missing {exc}") from exc
    except re.error as exc:
        raise ConfigError(f"critic settings hold a bad pattern: {exc}") from exc
    if not {"idea", "niche", "answer"} <= config.limits.keys():
        raise ConfigError("input.limits needs idea, niche and answer")
    return config


def load_config(path: str | Path | None = None) -> CriticConfig:
    file = Path(path) if path else find_file(settings.config_dir, "config", "critic.yaml")
    return parse_config(yaml.safe_load(file.read_text(encoding="utf-8")))
