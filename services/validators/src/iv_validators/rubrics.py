"""Rubric files as the validators use them: the feature-derived score and the blend.

The rubric's `feature_score` block says how computed features become a number from 0 to 5, and its
`blend` block says how that number is mixed with the model's judgment. Both are read from the file,
so changing a rubric (a new version) changes the scores without a code change.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from itertools import pairwise
from typing import Any

import yaml

from ivcommon.settings import settings

from .config import ConfigError, find_dirs

_FILE = re.compile(r"^(?P<dimension>[a-z_]+)@v(?P<version>\d+)\.yaml$")


def rubric_id(rubric: dict[str, Any]) -> str:
    return f"{rubric['dimension']}@v{rubric['version']}"


@lru_cache(maxsize=64)
def load_rubric(dimension: str, version: int | None = None) -> dict[str, Any]:
    """`rubrics/<dimension>@v<n>.yaml`. Without a version, the highest one present is used."""
    for directory in find_dirs(settings.rubrics_dir, "rubrics"):
        versions = sorted(
            int(match["version"])
            for match in (_FILE.match(path.name) for path in directory.glob(f"{dimension}@v*.yaml"))
            if match
        )
        wanted = version if version is not None else (versions[-1] if versions else None)
        if wanted is None or wanted not in versions:
            continue
        rubric = yaml.safe_load((directory / f"{dimension}@v{wanted}.yaml").read_text(encoding="utf-8"))
        if not isinstance(rubric, dict) or rubric.get("dimension") != dimension or rubric.get("version") != wanted:
            raise ConfigError(f"rubric file {dimension}@v{wanted}.yaml does not match its name")
        blend = rubric.get("blend") or {}
        if abs(float(blend.get("model", 0)) + float(blend.get("features", 0)) - 1.0) > 1e-6:
            raise ConfigError(f"rubric {dimension}@v{wanted}: blend weights must add to 1")
        return rubric
    raise ConfigError(f"no rubric file for {dimension}" + (f"@v{version}" if version is not None else ""))


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int | float) and not math.isnan(value):
        return float(value)
    return None


def interpolate(points: list[list[float]], x: float) -> float:
    """Straight lines between [x, y] points. Outside the listed range the end value holds."""
    ordered = sorted((float(px), float(py)) for px, py in points)
    if x <= ordered[0][0]:
        return ordered[0][1]
    for (x0, y0), (x1, y1) in pairwise(ordered):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y1
    return ordered[-1][1]


def feature_score(rubric: dict[str, Any], features: dict[str, Any]) -> float | None:
    """The 0 to 5 score that the computed features alone give, as the rubric's `feature_score`
    block defines it. None when no listed feature could be computed."""
    spec = rubric.get("feature_score") or {}
    total = weights = 0.0
    for term in spec.get("terms") or []:
        value = _number(features.get(term["feature"]))
        if value is None:
            continue  # left out: the remaining weights are rescaled
        total += float(term["weight"]) * interpolate(term["points"], value)
        weights += float(term["weight"])
    if weights <= 0:
        return None
    score = 5.0 * total / weights
    for cap in spec.get("caps") or []:
        value = _number(features.get(cap["feature"]))
        if value is None:
            continue
        if ("above" in cap and value > float(cap["above"])) or ("below" in cap and value < float(cap["below"])):
            score = min(score, float(cap["max_score"]))
    return round(min(5.0, max(0.0, score)), 2)


def round_half(value: float) -> float:
    """Nearest 0.5, halves rounded up, kept inside 0 to 5."""
    return min(5.0, max(0.0, math.floor(value * 2 + 0.5 + 1e-9) / 2))


def blend(rubric: dict[str, Any], model_score: float, features_score: float | None) -> float:
    """Model judgment and feature score mixed by the rubric's weights, rounded to the nearest 0.5.
    With no feature score the model's judgment stands alone."""
    if features_score is None:
        return round_half(model_score)
    weights = rubric["blend"]
    return round_half(float(weights["model"]) * model_score + float(weights["features"]) * features_score)
