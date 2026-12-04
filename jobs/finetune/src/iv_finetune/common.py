"""Paths, settings and JSONL helpers shared by the pipeline scripts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from ivcommon.schemas import DIMENSIONS

JOB_DIR = Path(__file__).resolve().parents[2]  # jobs/finetune
DATA_DIR = JOB_DIR / "data"
OUTPUT_DIR = JOB_DIR / "output"  # ignored by git: adapters, merged weights, GGUF files
RESULTS_DIR = JOB_DIR / "results"  # tracked by git: settings and the comparison table
CONFIG_PATH = JOB_DIR / "config.yaml"

LEVELS: tuple[int, ...] = (0, 1, 2, 3, 4, 5)
__all__ = ["DIMENSIONS", "LEVELS"]

_SPACES = re.compile(r"\s+")
_NOT_WORD = re.compile(r"[^a-z0-9 ]+")


class PipelineError(RuntimeError):
    """A step cannot continue. The message says what to do next."""


def repo_root() -> Path:
    for parent in JOB_DIR.parents:
        if (parent / "libs" / "common" / "ivcommon").is_dir():
            return parent
    return JOB_DIR.parents[1]


def repo_config(name: str) -> Path:
    """A file of the repository's `config/` directory (CONFIG_DIR overrides, as in the services)."""
    mounted = Path(os.getenv("CONFIG_DIR", "/config")) / name
    return mounted if mounted.is_file() else repo_root() / "config" / name


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    file = Path(path) if path else CONFIG_PATH
    raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise PipelineError(f"{file} is not a mapping")
    return raw


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    file = Path(path)
    if not file.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with file.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise PipelineError(f"{file}:{number} is not valid JSON: {exc}") from exc
            if isinstance(row, dict):
                rows.append(row)
    return rows


def dumps(row: Any) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> int:
    """Write through a temporary file, so an interrupted run never leaves half a file."""
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(file.name + ".tmp")
    count = 0
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(dumps(row) + "\n")
            count += 1
    temporary.replace(file)
    return count


def append_jsonl(path: str | Path, row: dict[str, Any]) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps(row) + "\n")


def write_json(path: str | Path, value: Any) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


SELECTION_FILE = "review_selection.json"  # in the data directory: the rows reserved for hand-checking


def read_selection(data_dir: str | Path) -> dict[str, Any]:
    """The recorded review selection, or empty lists when nothing was reserved yet."""
    file = Path(data_dir) / SELECTION_FILE
    if not file.is_file():
        return {"row_ids": [], "idea_ids": []}
    try:
        value = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise PipelineError(f"{file} is not valid JSON: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("row_ids"), list) or not isinstance(value.get("idea_ids"), list):
        raise PipelineError(f"{file} must hold the lists `row_ids` and `idea_ids`")
    return value


def stable_hash(*parts: object, length: int = 10) -> str:
    return hashlib.sha1("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:length]


def norm_text(text: str) -> str:
    """Lower-case words only, so the same idea is recognised despite spacing or punctuation."""
    return _SPACES.sub(" ", _NOT_WORD.sub(" ", text.lower())).strip()


def one_line(text: Any) -> str:
    return _SPACES.sub(" ", str(text)).strip()


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_output() -> None:
    """Printing must never fail on a console that cannot show a character (Windows code pages)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
