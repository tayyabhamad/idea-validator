"""Rules of the Verdict Engine, loaded from the ConfigMap file `verdict.yaml`."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ivcommon.schemas import DIMENSIONS


class RulesError(ValueError):
    """The rules file is missing a value or breaks an invariant."""


@dataclass(frozen=True)
class Rules:
    weights: dict[str, dict[str, float]]
    t_go: float
    t_no: float
    floor: float
    confidence_min: float
    mean_weight: float
    sources_weight: float
    sources_full: int
    min_sources: int
    min_platforms: int
    differentiation_min: float
    weight_delta: float
    score_delta: float
    challenge_step: float
    challenge_max: float
    challenge_confidence_step: float
    whatif_step: float
    max_options: int
    engine_version: str
    weights_version: str
    hints: dict[str, str] = field(default_factory=dict)

    def weights_for(self, goal: str) -> dict[str, float]:
        if goal not in self.weights:
            raise RulesError(f"no weights for goal {goal!r}")
        return self.weights[goal]

    def public(self) -> dict[str, Any]:
        return {
            "versions": {"engine": self.engine_version, "profile_weights": self.weights_version},
            "weights": self.weights,
            "thresholds": {"T_go": self.t_go, "T_no": self.t_no, "floor": self.floor},
            "confidence_min": self.confidence_min,
            "evidence_gate": {"min_sources": self.min_sources, "min_platforms": self.min_platforms},
            "duplicate_gate": {"differentiation_min": self.differentiation_min},
            "sensitivity": {"weight_delta": self.weight_delta, "score_delta": self.score_delta},
            "challenge": {"score_step": self.challenge_step, "score_max": self.challenge_max,
                          "confidence_step": self.challenge_confidence_step},
        }


def default_path() -> Path:
    """The mounted ConfigMap if present, otherwise the repository's own config file."""
    mounted = Path(os.getenv("CONFIG_DIR", "/config")) / "verdict.yaml"
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "verdict.yaml"
        if candidate.exists():
            return candidate
    raise RulesError("verdict.yaml not found: set CONFIG_DIR")


def parse_rules(raw: dict[str, Any]) -> Rules:
    try:
        weights = {
            goal: {dim: float(row[dim]) for dim in DIMENSIONS} for goal, row in raw["weights"].items()
        }
        rules = Rules(
            weights=weights,
            t_go=float(raw["thresholds"]["T_go"]),
            t_no=float(raw["thresholds"]["T_no"]),
            floor=float(raw["thresholds"]["floor"]),
            confidence_min=float(raw["confidence"]["min"]),
            mean_weight=float(raw["confidence"]["mean_weight"]),
            sources_weight=float(raw["confidence"]["sources_weight"]),
            sources_full=int(raw["confidence"]["sources_full"]),
            min_sources=int(raw["evidence_gate"]["min_sources"]),
            min_platforms=int(raw["evidence_gate"]["min_platforms"]),
            differentiation_min=float(raw["duplicate_gate"]["differentiation_min"]),
            weight_delta=float(raw["sensitivity"]["weight_delta"]),
            score_delta=float(raw["sensitivity"]["score_delta"]),
            challenge_step=float(raw["challenge"]["score_step"]),
            challenge_max=float(raw["challenge"]["score_max"]),
            challenge_confidence_step=float(raw["challenge"]["confidence_step"]),
            whatif_step=float(raw["what_if"]["step"]),
            max_options=int(raw["what_if"]["max_options"]),
            engine_version=str(raw["engine_version"]),
            weights_version=str(raw["weights_version"]),
            hints={str(k): str(v) for k, v in (raw.get("hints") or {}).items()},
        )
    except KeyError as exc:
        raise RulesError(f"verdict rules are missing {exc}") from exc
    for goal, row in rules.weights.items():
        if abs(sum(row.values()) - 100.0) > 1e-6:
            raise RulesError(f"weights for {goal} add to {sum(row.values())}, not 100")
        if any(value < 0 for value in row.values()):
            raise RulesError(f"weights for {goal} contain a negative value")
    if not 0 <= rules.t_no < rules.t_go <= 100:
        raise RulesError("thresholds must satisfy 0 <= T_no < T_go <= 100")
    if not 0 <= rules.floor <= 5:
        raise RulesError("floor must be between 0 and 5")
    if rules.whatif_step <= 0 or rules.sources_full <= 0:
        raise RulesError("what_if.step and confidence.sources_full must be positive")
    return rules


def load_rules(path: str | Path | None = None) -> Rules:
    file = Path(path) if path else default_path()
    return parse_rules(yaml.safe_load(file.read_text(encoding="utf-8")))
