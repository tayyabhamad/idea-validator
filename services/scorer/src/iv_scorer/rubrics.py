"""Rubric files: `rubrics/<dimension>@v<n>.yaml`, loaded by name and version."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ivcommon.schemas import DIMENSIONS
from ivcommon.settings import settings

from .config import find_dirs

LEVELS = (0, 1, 2, 3, 4, 5)
OUTPUT_FIELDS = ("score", "confidence", "evidence_ids", "reason")
_FILE = re.compile(r"^(?P<dimension>[a-z_]+)@v(?P<version>\d+)\.yaml$")


class RubricError(ValueError):
    """A rubric file is missing or breaks the format the course guide requires."""


def rubric_id(rubric: dict[str, Any]) -> str:
    """The version string recorded on every score, for example `demand_pain@v1`."""
    return f"{rubric['dimension']}@v{rubric['version']}"


def parse_rubric(raw: Any, dimension: str, version: int | None = None) -> dict[str, Any]:
    """Check one rubric and return it with integer anchor keys."""
    if not isinstance(raw, dict):
        raise RubricError(f"rubric for {dimension} is not a mapping")
    if raw.get("dimension") != dimension:
        raise RubricError(f"rubric file for {dimension} says dimension {raw.get('dimension')!r}")
    if not isinstance(raw.get("version"), int) or (version is not None and raw["version"] != version):
        raise RubricError(f"rubric {dimension}: version {raw.get('version')!r} does not match the file name")
    if str(raw.get("scale")) != "0-5":
        raise RubricError(f"rubric {dimension}: scale must be 0-5")
    anchors = {int(level): str(text).strip() for level, text in (raw.get("anchors") or {}).items()}
    if sorted(anchors) != list(LEVELS) or not all(anchors.values()):
        raise RubricError(f"rubric {dimension}: a written anchor is needed for every score 0 to 5")
    features = raw.get("features")
    if not isinstance(features, list) or not features:
        raise RubricError(f"rubric {dimension}: features must list the computed feature names")
    if set(raw.get("output_schema") or ()) != set(OUTPUT_FIELDS):
        raise RubricError(f"rubric {dimension}: output_schema must be {', '.join(OUTPUT_FIELDS)}")
    blend = raw.get("blend") or {}
    try:
        total = float(blend["model"]) + float(blend["features"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RubricError(f"rubric {dimension}: blend needs model and features weights") from exc
    if abs(total - 1.0) > 1e-6 or min(float(blend["model"]), float(blend["features"])) < 0:
        raise RubricError(f"rubric {dimension}: blend weights must be non-negative and add to 1")
    levels = {example.get("level") for example in raw.get("examples") or [] if isinstance(example, dict)}
    if not set(LEVELS) <= levels:
        raise RubricError(f"rubric {dimension}: a worked example is needed for every level 0 to 5")
    return {**raw, "anchors": anchors}


def rubric_path(dimension: str, version: int | None = None) -> Path:
    """The file for this dimension. Without a version, the highest one present is used."""
    for directory in find_dirs(settings.rubrics_dir, "rubrics"):
        versions = sorted(
            int(match["version"])
            for match in (_FILE.match(path.name) for path in directory.glob(f"{dimension}@v*.yaml"))
            if match
        )
        wanted = version if version is not None else (versions[-1] if versions else None)
        if wanted is not None and wanted in versions:
            return directory / f"{dimension}@v{wanted}.yaml"
    raise RubricError(f"no rubric file for {dimension}" + (f"@v{version}" if version is not None else ""))


@lru_cache(maxsize=64)
def load_rubric(dimension: str, version: int | None = None) -> dict[str, Any]:
    path = rubric_path(dimension, version)
    match = _FILE.match(path.name)
    return parse_rubric(yaml.safe_load(path.read_text(encoding="utf-8")), dimension, int(match["version"]) if match else None)


def load_all() -> dict[str, dict[str, Any]]:
    """Every dimension's rubric in force. Raises RubricError if one is missing or invalid."""
    return {dimension: load_rubric(dimension) for dimension in DIMENSIONS}
