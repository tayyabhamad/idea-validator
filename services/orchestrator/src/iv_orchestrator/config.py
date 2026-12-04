"""Limits and prompt files the orchestrator reads: `config/budgets.yaml` and `prompts/orchestrator/`."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from ivcommon.schemas import BudgetExtend
from ivcommon.settings import settings


class ConfigError(ValueError):
    """A file is missing or lacks a value the orchestrator needs."""


def find_file(mounted_dir: str, repo_dir: str, relative: str) -> Path:
    """The mounted file if present, otherwise the repository's own copy (tests and local runs)."""
    mounted = Path(mounted_dir) / relative
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / repo_dir / relative
        if candidate.exists():
            return candidate
    raise ConfigError(f"{repo_dir}/{relative} not found")


# --------------------------------------------------------------------------- budgets


@dataclass(frozen=True)
class DeepSearch:
    min_evidence_items: int
    pages: int
    estimate_cost_usd: float
    extend: BudgetExtend


@dataclass(frozen=True)
class Debate:
    max_rounds: int
    ideas_per_round: int
    max_survivors: int


@dataclass(frozen=True)
class Limits:
    agent_timeout_s: float
    agent_retries: int
    parallel_validations: int
    retry_backoff_s: float = 0.3


@dataclass(frozen=True)
class Budgets:
    version: str
    runs: dict[str, BudgetExtend]
    deep_search: DeepSearch
    debate: Debate
    limits: Limits

    def caps(self, kind: str) -> BudgetExtend:
        if kind not in self.runs:
            raise ConfigError(f"no budget for run kind {kind!r}")
        return self.runs[kind]

    def with_limits(self, **changes: Any) -> Budgets:
        return replace(self, limits=replace(self.limits, **changes))


def parse_budgets(raw: dict[str, Any]) -> Budgets:
    try:
        deep = raw["deep_search"]
        debate = raw["debate"]
        limits = raw["limits"]
        budgets = Budgets(
            version=str(raw.get("budgets_version", "")),
            runs={kind: BudgetExtend.model_validate(caps) for kind, caps in raw["runs"].items()},
            deep_search=DeepSearch(
                min_evidence_items=int(deep["min_evidence_items"]),
                pages=int(deep["pages"]),
                estimate_cost_usd=float(deep["estimate_cost_usd"]),
                extend=BudgetExtend.model_validate(deep["extend"]),
            ),
            debate=Debate(
                max_rounds=int(debate["max_rounds"]),
                ideas_per_round=int(debate["ideas_per_round"]),
                max_survivors=int(debate["max_survivors"]),
            ),
            limits=Limits(
                agent_timeout_s=float(limits["agent_timeout_s"]),
                agent_retries=int(limits["agent_retries"]),
                parallel_validations=int(limits["parallel_validations"]),
            ),
        )
    except KeyError as exc:
        raise ConfigError(f"budgets.yaml is missing {exc}") from exc
    if budgets.debate.max_rounds < 1 or budgets.limits.parallel_validations < 1 or budgets.limits.agent_retries < 0:
        raise ConfigError("debate.max_rounds and limits.parallel_validations must be at least 1, retries at least 0")
    return budgets


def load_budgets(path: str | Path | None = None) -> Budgets:
    file = Path(path) if path else find_file(settings.config_dir, "config", "budgets.yaml")
    return parse_budgets(yaml.safe_load(file.read_text(encoding="utf-8")))


# --------------------------------------------------------------------------- prompts


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    system: str
    user: str

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"

    def render(self, **values: str) -> str:
        """Fill `{{name}}` placeholders. Values are inserted as data, never interpreted."""
        text = self.user
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", value)
        return text


def load_prompt(name: str, version: str = "v1") -> Prompt:
    """Read `prompts/orchestrator/<name>@<version>.md`: a `## system` and a `## user` section."""
    file = find_file(settings.prompts_dir, "prompts", f"orchestrator/{name}@{version}.md")
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in file.read_text(encoding="utf-8").splitlines():
        heading = line.strip().lower()
        if heading in ("## system", "## user"):
            current = heading[3:]
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    if "system" not in sections or "user" not in sections:
        raise ConfigError(f"{file.name} needs a '## system' and a '## user' section")
    return Prompt(name, version, "\n".join(sections["system"]).strip(), "\n".join(sections["user"]).strip())
