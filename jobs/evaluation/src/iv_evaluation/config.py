"""Paths and settings of the evaluation harness (`jobs/evaluation/config.yaml`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

CONFIG_NAME = "config.yaml"
CATEGORIES: tuple[str, ...] = ("clear_go", "clear_no_go", "borderline", "thin_evidence")


class EvalError(RuntimeError):
    """The harness cannot continue. The message says what to do next."""


def root_dir() -> Path:
    """The repository root in a checkout, `/app` in the image: the directory that holds `eval/`."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "eval" / "labelled").is_dir():
            return parent
    return here.parents[1]


def config_path() -> Path:
    """EVAL_CONFIG, else the file shipped with the job (beside `src/` in a checkout, in `/app` in the image)."""
    named = os.getenv("EVAL_CONFIG", "")
    if named:
        return Path(named)
    here = Path(__file__).resolve()
    for candidate in (here.parents[2] / CONFIG_NAME, here.parents[1] / "evaluation.yaml"):
        if candidate.is_file():
            return candidate
    raise EvalError("the evaluation config was not found: set EVAL_CONFIG")


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    file = Path(path) if path else config_path()
    raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise EvalError(f"{file} is not a mapping")
    return raw


def labelled_path() -> Path:
    return root_dir() / "eval" / "labelled" / "ideas.jsonl"


def results_dir() -> Path:
    return root_dir() / "eval" / "results"


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    file = Path(path)
    if not file.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(file.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise EvalError(f"{file}:{number} is not valid JSON: {exc}") from exc
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_json(path: str | Path, value: Any) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: str | Path) -> dict[str, Any]:
    file = Path(path)
    try:
        value = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise EvalError(f"{file} not found") from exc
    except ValueError as exc:
        raise EvalError(f"{file} is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise EvalError(f"{file} is not a JSON object")
    return value
