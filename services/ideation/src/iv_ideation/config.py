"""Limits of the three agents, and where their files are found."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """A prompt file is missing or malformed."""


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
class Limits:
    """Bounds on what one request may do. Debate rounds and spend are bounded by the orchestrator and the tool layer."""

    search_top_k: int = 6  # evidence items shown to the Gap Analyst and the Skeptic, per idea
    copy_top_k: int = 3  # top product hits compared with a new idea
    copy_name_ratio: float = 0.85  # a name at least this similar to an existing product's is a copy
    copy_summary_overlap: float = 0.8  # share of the pitch's words found in an existing product's text
    copy_min_words: int = 6  # a pitch shorter than this is not compared by words
    max_complaints: int = 3  # complaints or missing features the Gap Analyst may add to one idea
    max_objections: int = 3  # objections the Skeptic may raise against one idea
    concurrency: int = 4  # ideas worked on at the same time
    quote_chars: int = 500  # how much of one evidence quote goes into a prompt


LIMITS = Limits()
