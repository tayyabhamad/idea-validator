"""Feasibility and learning scorer: does the build fit the student, and what does it teach?

The build effort is computed in code from the component table in `config/effort.yaml`. One model
call only classifies the idea into components from that fixed list (names it invents are dropped);
if the call fails, keywords pick the components. Fills the feasibility gate's fact `effort_hours`.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pydantic import Field

from ivcommon.clients import LLMOutputError, ReplayMiss, ServiceError, llm_json
from ivcommon.schemas import IdeaInput, Model, ScorerResult, StudentProfile, VerdictFacts

from .base import Run, budget_refusal, unique
from .config import ConfigError, load_prompt, load_yaml
from .text import clean, keyword_pattern, tokens

SCORER = "feasibility_learning"
AGENT = "effort_estimator"
PROMPT = "components@v1"
DATA_OPEN, DATA_CLOSE = "<<<IDEA", "IDEA>>>"
_SKILL = re.compile(r"[^a-z0-9+#.]+")


class ComponentPick(Model):
    """The only thing the model decides: which components from the fixed list the idea needs."""

    components: list[str] = Field(min_length=1)


@dataclass(frozen=True)
class Component:
    name: str
    label: str
    hours: float
    skills: tuple[str, ...]
    compute: str
    cv: float
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class EffortTable:
    version: str
    base_hours: float
    unfamiliar_penalty: float
    default_components: tuple[str, ...]
    compute_levels: tuple[str, ...]
    aliases: dict[str, tuple[str, ...]]
    components: dict[str, Component]


def parse_table(raw: dict[str, Any]) -> EffortTable:
    try:
        levels = tuple(str(level) for level in raw["compute_levels"])
        components = {
            str(name): Component(
                name=str(name), label=str(row["label"]), hours=float(row["hours"]),
                skills=tuple(str(skill) for skill in row.get("skills") or ()),
                compute=str(row.get("compute", levels[0])), cv=float(row.get("cv", 0.3)),
                keywords=tuple(str(keyword) for keyword in row.get("keywords") or ()),
            )
            for name, row in raw["components"].items()
        }
        table = EffortTable(
            version=str(raw["effort_version"]), base_hours=float(raw["base_hours"]),
            unfamiliar_penalty=float(raw["unfamiliar_penalty"]),
            default_components=tuple(str(name) for name in raw["default_components"]),
            compute_levels=levels,
            aliases={str(skill): tuple(str(alias) for alias in names) for skill, names in (raw.get("skill_aliases") or {}).items()},
            components=components,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"effort.yaml is missing or has a bad value: {exc}") from exc
    for component in table.components.values():
        if component.compute not in table.compute_levels or component.hours <= 0:
            raise ConfigError(f"effort.yaml: component {component.name} has unknown compute or no hours")
    if not table.default_components or any(name not in table.components for name in table.default_components):
        raise ConfigError("effort.yaml: default_components must name components from the table")
    return table


@lru_cache(maxsize=1)
def effort_table() -> EffortTable:
    return parse_table(load_yaml("effort.yaml"))


def queries(idea: IdeaInput) -> list[tuple[str, list[str] | None, int | None]]:
    """(query, kinds filter, top_k): similar builds, then how such a thing is built."""
    return [
        (f"{idea.title}. {idea.text}", ["product"], 6),
        (f"how {idea.title or idea.text} is built: stack, data, effort, how long it took", None, 4),
    ]


# --------------------------------------------------------------------------- components


def keyword_components(text: str, table: EffortTable, limit: int) -> list[str]:
    """The fallback when the model call fails: components whose keywords appear in the idea,
    most keyword hits first. The default components when nothing matches."""
    lowered = " ".join(text.lower().split())
    hits = {
        name: sum(1 for keyword in component.keywords if keyword_pattern(keyword).search(lowered))
        for name, component in table.components.items()
    }
    order = list(table.components)
    ranked = sorted((name for name, count in hits.items() if count), key=lambda name: (-hits[name], order.index(name)))
    return ranked[:limit] or list(table.default_components)


async def pick_components(ctx: Run, table: EffortTable) -> tuple[list[str], str]:
    """Component names for the idea and where they came from: "model" or "keywords"."""
    config = ctx.settings["effort"]
    limit, idea = int(config["max_components"]), ctx.request.idea
    system = (
        load_prompt(PROMPT)
        .replace("{{components}}", "\n".join(f"{c.name}: {c.label}" for c in table.components.values()))
        .replace("{{open}}", DATA_OPEN)
        .replace("{{close}}", DATA_CLOSE)
    )
    user = "\n".join([DATA_OPEN, clean(idea.title, 200), clean(idea.text, 1500), DATA_CLOSE])
    try:
        picked, _ = await llm_json(
            agent=AGENT, system=system, user=user, schema=ComponentPick, run_id=ctx.run_id,
            tier=str(config["tier"]), parent_step=ctx.step, max_tokens=int(config["max_tokens"]), temperature=0.0,
        )
        names = [name for name in dict.fromkeys(n.strip() for n in picked.components) if name in table.components]
        if names:
            return names[:limit], "model"
    except ServiceError as exc:
        refused = budget_refusal(exc)
        if refused is not None:  # out of budget: the run stops and asks, it does not guess from keywords
            raise refused from exc
    except (LLMOutputError, ReplayMiss, ValueError):
        pass
    return keyword_components(ctx.idea_text, table, limit), "keywords"


# --------------------------------------------------------------------------- features


def _norm(skill: str) -> str:
    return _SKILL.sub(" ", skill.lower()).strip()


def has_skill(needed: str, student_skills: list[str], table: EffortTable) -> bool:
    """True when one of the student's skills is this skill, one of its aliases, or contains it."""
    names = {_norm(needed), *(_norm(alias) for alias in table.aliases.get(needed, ()))}
    needed_words = set(_norm(needed).split())
    for skill in student_skills:
        mine = _norm(skill)
        words = set(mine.split())
        if not words:
            continue
        if mine in names or words <= needed_words or any(set(name.split()) <= words for name in names):
            return True
    return False


def estimate(names: list[str], profile: StudentProfile, table: EffortTable) -> dict[str, Any]:
    """Effort in hours, summed in code, and how it compares with the student's hours, skills and compute."""
    chosen = [table.components[name] for name in names if name in table.components]
    base = table.base_hours + sum(component.hours for component in chosen)
    needed = list(dict.fromkeys(skill for component in chosen for skill in component.skills))
    missing = [skill for skill in needed if not has_skill(skill, profile.skills, table)]
    coverage = 1.0 if not needed else (len(needed) - len(missing)) / len(needed)
    effort = float(round(base * (1 + table.unfamiliar_penalty * (1 - coverage))))
    total = profile.total_hours
    levels = table.compute_levels
    compute_needed = max((component.compute for component in chosen), key=levels.index, default=levels[0])
    compute_fit = profile.compute in levels and levels.index(profile.compute) >= levels.index(compute_needed)
    return {
        "effort_hours": effort,
        "base_effort_hours": base,
        "total_hours": total,
        "hours_margin": round(total - effort, 1),
        "hours_margin_ratio": round((total - effort) / total, 3) if total > 0 else -1.0,
        "skill_coverage": round(coverage, 3),
        "compute_fit": 1 if compute_fit else 0,
        "compute_needed": compute_needed,
        "components": [component.name for component in chosen],
        "needed_skills": needed,
        "missing_skills": missing,
        "effort_version": table.version,
    }


def learning_features(
    names: list[str], effort: dict[str, Any], profile: StudentProfile, idea_text: str, table: EffortTable
) -> dict[str, Any]:
    """What the build teaches: new skills, overlap with the student's interests, CV value."""
    chosen = [table.components[name] for name in names if name in table.components]
    needed: list[str] = effort["needed_skills"]
    touched = tokens(" ".join([idea_text, *(f"{c.name} {c.label} {' '.join(c.skills)}" for c in chosen)]))
    wanted = [
        interest for interest in profile.interests
        if tokens(interest) & touched or any(has_skill(skill, [interest], table) for skill in needed)
    ]
    best = sorted((component.cv for component in chosen), reverse=True)[:2]
    return {
        "n_new_skills": len(effort["missing_skills"]),
        "new_skills": effort["missing_skills"],
        # None when the student listed no interests: the rubric's feature score leaves the term out.
        "interest_overlap": round(len(wanted) / len(profile.interests), 3) if profile.interests else None,
        "matched_interests": wanted,
        "cv_value": round(sum(best) / len(best), 3) if best else 0.0,
        "components": effort["components"],
    }


async def run(ctx: Run) -> ScorerResult:
    table, idea, profile = effort_table(), ctx.request.idea, ctx.request.profile
    components_task = asyncio.create_task(pick_components(ctx, table))
    found = await asyncio.gather(*(ctx.search(query, kinds=kinds, top_k=top_k) for query, kinds, top_k in queries(idea)))
    names, source = await components_task
    evidence = unique([item for items in found for item in items])

    effort = {**estimate(names, profile, table), "effort_source": source}
    learning = learning_features(names, effort, profile, ctx.idea_text, table)
    scores = await asyncio.gather(
        ctx.judge("feasibility", evidence, effort), ctx.judge("learning", evidence, learning)
    )
    # The effort is computed in code, so the feasibility gate has it even when the scores abstain.
    return ScorerResult(
        scorer="feasibility_learning", scores=list(scores),
        facts=VerdictFacts(effort_hours=effort["effort_hours"]), evidence=evidence,
    )
