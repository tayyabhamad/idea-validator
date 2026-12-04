"""Risk scorer: legal, privacy, safety and platform-dependency concerns.

Blockers come only from the rules in `config/risk_rules.yaml`, matched in code against the idea's
own title and text. A model never names a blocker. Fills the risk gate's fact `risk_blockers`.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ivcommon.schemas import IdeaInput, ScorerResult, VerdictFacts

from .base import Run, unique
from .config import ConfigError, load_yaml

SCORER = "risk"
CATEGORIES = ("legal", "safety", "privacy", "platform")
SEVERITIES = ("blocker", "concern")


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    severity: str
    name: str  # what the verdict card shows
    any_of: tuple[re.Pattern[str], ...]
    all_of: tuple[re.Pattern[str], ...] = ()
    unless: tuple[re.Pattern[str], ...] = ()

    def matches(self, text: str) -> bool:
        return (
            any(pattern.search(text) for pattern in self.any_of)
            and all(pattern.search(text) for pattern in self.all_of)
            and not any(pattern.search(text) for pattern in self.unless)
        )


def _compile(patterns: Any) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(str(pattern), re.IGNORECASE) for pattern in patterns or ())


def parse_rules(raw: dict[str, Any]) -> tuple[Rule, ...]:
    rules: list[Rule] = []
    try:
        for row in raw["rules"]:
            rule = Rule(
                id=str(row["id"]), category=str(row["category"]), severity=str(row["severity"]), name=str(row["name"]),
                any_of=_compile(row["any"]), all_of=_compile(row.get("all")), unless=_compile(row.get("unless")),
            )
            if rule.category not in CATEGORIES or rule.severity not in SEVERITIES or not rule.any_of or not rule.name:
                raise ConfigError(f"risk rule {rule.id}: bad category, severity, name or empty `any`")
            rules.append(rule)
    except (KeyError, TypeError, re.error) as exc:
        raise ConfigError(f"risk_rules.yaml is missing a field or has a bad pattern: {exc}") from exc
    if len({rule.id for rule in rules}) != len(rules):
        raise ConfigError("risk_rules.yaml: rule ids must be unique")
    return tuple(rules)


@lru_cache(maxsize=1)
def risk_rules() -> tuple[Rule, ...]:
    return parse_rules(load_yaml("risk_rules.yaml"))


def queries(idea: IdeaInput) -> list[tuple[str, list[str] | None, int | None]]:
    """(query, kinds filter, top_k): similar things, then trouble that similar things ran into."""
    return [
        (f"{idea.title}. {idea.text}", None, 6),
        (f"{idea.title or idea.text}: privacy, legal trouble, terms of service, ban, data leak", None, 6),
    ]


def match_rules(idea: IdeaInput, rules: tuple[Rule, ...]) -> list[Rule]:
    text = " ".join(f"{idea.title}. {idea.text}".split())
    return [rule for rule in rules if rule.matches(text)]


def compute_features(matched: list[Rule], version: str = "") -> dict[str, Any]:
    blockers = [rule for rule in matched if rule.severity == "blocker"]
    concerns = [rule for rule in matched if rule.severity == "concern"]
    return {
        "n_blockers": len(blockers),
        "n_concerns": len(concerns),
        "platform_dependency": sum(1 for rule in matched if rule.category == "platform"),
        "private_data": 1 if any(rule.category == "privacy" for rule in matched) else 0,
        "blockers": [rule.name for rule in blockers],
        "concerns": [rule.name for rule in concerns],
        "rules": [rule.id for rule in matched],
        "rules_version": version,
    }


async def run(ctx: Run) -> ScorerResult:
    idea = ctx.request.idea
    found = await asyncio.gather(*(ctx.search(query, kinds=kinds, top_k=top_k) for query, kinds, top_k in queries(idea)))
    evidence = unique([item for items in found for item in items])
    matched = match_rules(idea, risk_rules())
    features = compute_features(matched, str(load_yaml("risk_rules.yaml").get("risk_rules_version", "")))
    score = await ctx.judge("risk", evidence, features)
    # Blockers are named by rule, so the risk gate has them even when the score abstains.
    return ScorerResult(
        scorer="risk", scores=[score], facts=VerdictFacts(risk_blockers=features["blockers"]), evidence=evidence,
    )
