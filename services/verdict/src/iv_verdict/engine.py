"""The Verdict Engine (M11).

Plain code, no model, no clock, no randomness: the same input always gives the same
output. Models produce evidence-backed scores; this module alone turns them into a verdict.

Order of evaluation (Description, Figure 4):
  1. evidence gate      -> INSUFFICIENT_EVIDENCE
  2. feasibility gate   -> NO-GO, hours gap stated
  3. risk gate          -> NO-GO, blocker named
  4. duplicate gate     -> NO-GO, product named (unless Differentiation is high enough)
  5. weighted score, 0 to 100
  6. overall confidence -> INSUFFICIENT_EVIDENCE when too low
  7. thresholds and floor -> GO, PIVOT or NO-GO
  8. sensitivity check  -> STABLE or BORDERLINE
  9. what would make this GO
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ivcommon.schemas import (
    DIMENSIONS,
    FLOOR_DIMENSIONS,
    ChallengeAdjustment,
    DimensionScore,
    Flip,
    GoOption,
    Sensitivity,
    Verdict,
    VerdictFacts,
    VerdictRequest,
    WhatIfChange,
)

from .config import Rules

GATES = ("evidence", "feasibility", "risk", "duplicate")
EPS = 1e-9
# How the reasons name the dimensions. The keys stay in every other field.
DIMENSION_NAMES = {
    "demand_pain": "demand and pain",
    "competition": "competition",
    "differentiation": "differentiation",
    "feasibility": "feasibility",
    "risk": "risk",
    "learning": "learning and portfolio value",
}


# --------------------------------------------------------------------------- arithmetic


def weighted_score(values: dict[str, float], weights: dict[str, float]) -> float:
    """Sum of weight x score, scaled to 0..100. Weights add to 100 and scores run 0..5."""
    return round(sum(weights[d] * values[d] for d in DIMENSIONS) / 5.0, 6)


def shift_weight(weights: dict[str, float], dim: str, factor: float) -> dict[str, float]:
    """Move one weight by `factor` (0.2 is +20 percent) and share the difference among the
    other weights in proportion, so the total stays at 100."""
    old = weights[dim]
    new = old * (1 + factor)
    others = sum(weights[d] for d in DIMENSIONS if d != dim)
    if others <= 0:
        return dict(weights)
    freed = old - new
    return {d: (new if d == dim else weights[d] + freed * weights[d] / others) for d in DIMENSIONS}


def overall_confidence(confs: dict[str, float], n_sources: int, rules: Rules) -> float:
    mean = sum(confs[d] for d in DIMENSIONS) / len(DIMENSIONS)
    value = rules.mean_weight * mean + rules.sources_weight * min(1.0, n_sources / rules.sources_full)
    return round(value, 6)


def apply_adjustments(
    scores: dict[str, DimensionScore], adjustments: list[ChallengeAdjustment], rules: Rules
) -> dict[str, DimensionScore]:
    """Challenge: each objection the critic accepted lowers the matching score by one step,
    up to the maximum, and lowers its confidence by one confidence step per counted objection."""
    accepted: dict[str, int] = {}
    for adjustment in adjustments:
        accepted[adjustment.dimension] = accepted.get(adjustment.dimension, 0) + adjustment.accepted_objections
    max_counted = int(round(rules.challenge_max / rules.challenge_step))
    adjusted = dict(scores)
    for dim, count in accepted.items():
        current = scores.get(dim)
        if current is None or current.score is None or count <= 0:
            continue
        counted = min(count, max_counted)
        adjusted[dim] = current.model_copy(
            update={
                "score": max(0.0, round(current.score - counted * rules.challenge_step, 6)),
                "confidence": max(0.0, round(current.confidence - counted * rules.challenge_confidence_step, 6)),
            }
        )
    return adjusted


# --------------------------------------------------------------------------- scoring stage


@dataclass(frozen=True)
class Stage:
    label: str
    score: float
    weakest: str
    breaches: tuple[str, ...]


def weakest_dimension(values: dict[str, float], weights: dict[str, float], among: tuple[str, ...]) -> str:
    """Lowest score wins. Ties go to the heavier weight, then to the fixed dimension order."""
    return min(among, key=lambda d: (values[d], -weights[d], DIMENSIONS.index(d)))


def score_stage(values: dict[str, float], weights: dict[str, float], has_duplicate: bool, rules: Rules) -> Stage:
    """Duplicate gate plus thresholds. This is the part that sensitivity runs repeat."""
    score = weighted_score(values, weights)
    breaches = tuple(d for d in FLOOR_DIMENSIONS if values[d] < rules.floor - EPS)
    weakest = weakest_dimension(values, weights, breaches or DIMENSIONS)
    if has_duplicate and values["differentiation"] < rules.differentiation_min - EPS:
        return Stage("NO-GO", score, "differentiation", breaches)
    if score >= rules.t_go - EPS and not breaches:
        label = "GO"
    elif score >= rules.t_no - EPS:
        label = "PIVOT"
    else:
        label = "NO-GO"
    return Stage(label, score, weakest, breaches)


def run_sensitivity(
    values: dict[str, float],
    confs: dict[str, float],
    weights: dict[str, float],
    has_duplicate: bool,
    rules: Rules,
    base_label: str,
) -> Sensitivity:
    """Recompute with each weight moved up and down, and the least confident score moved
    up and down. Six weights x 2 + 2 = 14 runs. Any run with a different verdict is a flip."""
    flips: list[Flip] = []
    runs = 0
    percent = int(round(rules.weight_delta * 100))
    for dim in DIMENSIONS:
        for sign, word in ((1, "+"), (-1, "-")):
            runs += 1
            stage = score_stage(values, shift_weight(weights, dim, sign * rules.weight_delta), has_duplicate, rules)
            if stage.label != base_label:
                flips.append(Flip(change=f"{dim} weight {word}{percent}%", score=round(stage.score, 2), verdict=stage.label))
    least = min(DIMENSIONS, key=lambda d: (confs[d], values[d], DIMENSIONS.index(d)))
    for sign, word in ((1, "+"), (-1, "-")):
        runs += 1
        moved = dict(values)
        moved[least] = min(5.0, max(0.0, values[least] + sign * rules.score_delta))
        stage = score_stage(moved, weights, has_duplicate, rules)
        if stage.label != base_label:
            flips.append(Flip(change=f"{least} score {word}{rules.score_delta:g}", score=round(stage.score, 2), verdict=stage.label))
    return Sensitivity(runs=runs, flipped=len(flips), flips=flips)


# --------------------------------------------------------------------------- full evaluation


@dataclass
class Core:
    label: str
    gates: dict[str, str]
    details: dict[str, str] = field(default_factory=dict)
    stability: str = "STABLE"
    score: float | None = None
    confidence: float | None = None
    weakest: str | None = None
    sensitivity: Sensitivity = field(default_factory=Sensitivity)
    reasons: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def evaluate(
    values: dict[str, float],
    confs: dict[str, float],
    missing_dims: list[str],
    total_hours: float,
    facts: VerdictFacts,
    weights: dict[str, float],
    goal: str,
    rules: Rules,
) -> Core:
    gates = {gate: "not_checked" for gate in GATES}
    core = Core(label="INSUFFICIENT_EVIDENCE", gates=gates)

    # 1. Evidence gate.
    problems: list[str] = []
    if facts.n_sources < rules.min_sources:
        problems.append(f"{facts.n_sources} independent source(s) found, {rules.min_sources} needed")
    if facts.n_platforms < rules.min_platforms:
        problems.append(f"{facts.n_platforms} platform(s) found, {rules.min_platforms} needed")
    if missing_dims:
        problems.append("no evidence-backed score for: " + ", ".join(missing_dims))
    if problems:
        gates["evidence"] = "fail"
        core.details["evidence"] = "; ".join(problems)
        core.missing = problems
        core.reasons.append("Evidence gate failed, so the engine does not guess: " + core.details["evidence"] + ".")
        return core
    gates["evidence"] = "pass"

    # 2. Feasibility gate.
    if facts.effort_hours is None:
        gates["feasibility"] = "fail"
        core.details["feasibility"] = "no build effort estimate"
        core.missing = ["build effort estimate"]
        core.reasons.append("No build effort estimate was produced, so feasibility cannot be checked.")
        return core
    if facts.effort_hours > total_hours + EPS:
        gap = facts.effort_hours - total_hours
        gates["feasibility"] = "fail"
        core.label = "NO-GO"
        core.details["feasibility"] = (
            f"needs about {facts.effort_hours:.0f} h, {total_hours:.0f} h available, {gap:.0f} h short"
        )
        core.reasons.append("Feasibility gate failed: " + core.details["feasibility"] + ".")
        return core
    gates["feasibility"] = "pass"

    # 3. Risk gate.
    if facts.risk_blockers:
        gates["risk"] = "fail"
        core.label = "NO-GO"
        core.details["risk"] = "blocker: " + "; ".join(facts.risk_blockers)
        core.reasons.append("Risk gate failed, " + core.details["risk"] + ".")
        return core
    gates["risk"] = "pass"

    # 4. Duplicate gate.
    has_duplicate = bool(facts.duplicates)
    if has_duplicate and values["differentiation"] < rules.differentiation_min - EPS:
        names = ", ".join(hit.name for hit in facts.duplicates)
        gates["duplicate"] = "fail"
        core.label = "NO-GO"
        core.details["duplicate"] = (
            f"same core features for the same user as: {names} "
            f"(differentiation {values['differentiation']:g} is below {rules.differentiation_min:g})"
        )
        core.reasons.append("Duplicate gate failed: " + core.details["duplicate"] + ".")
        return core
    gates["duplicate"] = "pass"
    core.reasons.append("All four gates passed.")

    # 5. Weighted score.
    stage = score_stage(values, weights, has_duplicate, rules)
    core.score = round(stage.score, 2)
    core.weakest = stage.weakest
    core.reasons.append(f"Weighted score {core.score:g} of 100 using the {goal.replace('_', ' ')} weights.")

    # 6. Overall confidence.
    confidence = overall_confidence(confs, facts.n_sources, rules)
    core.confidence = round(confidence, 3)
    if confidence < rules.confidence_min - EPS:
        core.missing = [f"overall confidence {core.confidence:g} is below {rules.confidence_min:g}"]
        core.reasons.append("Confidence is too low to give a verdict: " + core.missing[0] + ".")
        return core

    # 7. Thresholds and floor.
    core.label = stage.label
    weakest = DIMENSION_NAMES.get(stage.weakest or "", stage.weakest or "")
    if stage.label == "GO":
        core.reasons.append(
            f"Score is at or above the GO line ({rules.t_go:g}) and no score is below the floor ({rules.floor:g})."
        )
    elif stage.label == "PIVOT":
        if stage.breaches:
            below = ", ".join(DIMENSION_NAMES.get(name, name) for name in stage.breaches)
            core.reasons.append(f"Below the floor ({rules.floor:g}) on: {below}. Weakest dimension: {weakest}.")
        else:
            core.reasons.append(
                f"Score is between the NO-GO line ({rules.t_no:g}) and the GO line ({rules.t_go:g}). "
                f"Weakest dimension: {weakest}."
            )
    else:
        core.reasons.append(f"Score is below the NO-GO line ({rules.t_no:g}).")

    # 8. Sensitivity.
    core.sensitivity = run_sensitivity(values, confs, weights, has_duplicate, rules, core.label)
    if core.sensitivity.flipped:
        core.stability = "BORDERLINE"
        first = core.sensitivity.flips[0]
        core.reasons.append(
            f"Borderline: {core.sensitivity.flipped} of {core.sensitivity.runs} sensitivity runs change the verdict, "
            f"for example {first.change} gives {first.verdict} at {first.score:g}."
        )
    else:
        core.reasons.append(f"Stable: none of the {core.sensitivity.runs} sensitivity runs changes the verdict.")
    return core


# --------------------------------------------------------------------------- what would make this GO


def go_options(
    core: Core,
    values: dict[str, float],
    confs: dict[str, float],
    missing_dims: list[str],
    total_hours: float,
    weeks_times_team: float,
    facts: VerdictFacts,
    weights: dict[str, float],
    goal: str,
    rules: Rules,
) -> list[GoOption]:
    """The smallest changes that would turn this verdict into a GO (or a borderline GO into a stable one)."""
    if core.label == "GO" and core.stability == "STABLE":
        return []

    def again(
        new_values: dict[str, float] | None = None,
        new_hours: float | None = None,
        new_facts: VerdictFacts | None = None,
    ) -> Core:
        return evaluate(
            new_values or values, confs, missing_dims, total_hours if new_hours is None else new_hours,
            new_facts or facts, weights, goal, rules,
        )

    def option(change: str, kind: str, result: Core, **extra: object) -> GoOption:
        return GoOption(
            change=change, kind=kind, new_score=result.score,  # type: ignore[arg-type]
            new_verdict=result.label, new_stability=result.stability, **extra,  # type: ignore[arg-type]
        )

    gates = core.gates
    if gates["evidence"] == "fail":
        if missing_dims:
            return [GoOption(change="Collect evidence the scorers can cite for: " + ", ".join(missing_dims),
                             kind="evidence", new_verdict="UNKNOWN")]
        need_sources = max(0, rules.min_sources - facts.n_sources)
        need_platforms = max(0, rules.min_platforms - facts.n_platforms)
        patched = facts.model_copy(update={
            "n_sources": max(facts.n_sources, rules.min_sources),
            "n_platforms": max(facts.n_platforms, rules.min_platforms),
        })
        parts = []
        if need_sources:
            parts.append(f"{need_sources} more independent source(s)")
        if need_platforms:
            parts.append(f"evidence on {need_platforms} more platform(s)")
        return [option("Find " + " and ".join(parts), "evidence", again(new_facts=patched))]

    if gates["feasibility"] == "fail":
        if facts.effort_hours is None:
            return [GoOption(change="Describe the scope so the build effort can be estimated",
                             kind="hours", new_verdict="UNKNOWN")]
        gap = facts.effort_hours - total_hours
        options = [option(
            f"Cut scope by about {gap:.0f} h, to what fits in {total_hours:.0f} h", "hours",
            again(new_facts=facts.model_copy(update={"effort_hours": total_hours})),
        )]
        if weeks_times_team > 0:
            per_week = math.ceil(facts.effort_hours / weeks_times_team)
            options.append(option(
                f"Raise the time budget to about {per_week} h per person per week", "hours",
                again(new_hours=facts.effort_hours),
            ))
        return options

    if gates["risk"] == "fail":
        return [option("Remove the blocker: " + "; ".join(facts.risk_blockers), "risk",
                       again(new_facts=facts.model_copy(update={"risk_blockers": []})))]

    if gates["duplicate"] == "fail":
        target = rules.differentiation_min
        names = ", ".join(hit.name for hit in facts.duplicates)
        return [option(
            f"Raise differentiation from {values['differentiation']:g} to {target:g} so it clearly differs from {names}",
            "duplicate", again(new_values={**values, "differentiation": target}),
            dimension="differentiation", from_score=values["differentiation"], to_score=target,
        )]

    if core.label == "INSUFFICIENT_EVIDENCE":  # confidence too low
        for n in range(facts.n_sources + 1, rules.sources_full + 1):
            result = again(new_facts=facts.model_copy(update={"n_sources": n}))
            if result.label != "INSUFFICIENT_EVIDENCE":
                return [option(f"Add {n - facts.n_sources} more independent source(s)", "evidence", result)]
        return [GoOption(change="Find stronger evidence: the scorers' confidence is too low for any verdict",
                         kind="evidence", new_verdict="UNKNOWN")]

    # Score-based verdicts: raise one dimension by the smallest number of steps.
    step = rules.whatif_step
    want_stable = core.label == "GO"
    found: list[tuple[int, int, float, GoOption]] = []
    for dim in DIMENSIONS:
        fallback: tuple[int, float, Core] | None = None
        chosen: tuple[int, float, Core] | None = None
        k = 1
        while values[dim] + k * step <= 5.0 + EPS:
            new_value = round(values[dim] + k * step, 6)
            result = again(new_values={**values, dim: new_value})
            if result.label == "GO":
                if result.stability == "STABLE":
                    chosen = (k, new_value, result)
                    break
                if fallback is None and not want_stable:
                    fallback = (k, new_value, result)
            k += 1
        pick = chosen or fallback
        if pick is None:
            continue
        steps, new_value, result = pick
        hint = rules.hints.get(dim, "")
        text = f"Raise {dim} from {values[dim]:g} to {new_value:g}" + (f": {hint}" if hint else "")
        found.append((
            0 if result.stability == "STABLE" else 1, steps, -(result.score or 0.0),
            option(text, "score", result, dimension=dim, from_score=values[dim], to_score=new_value),
        ))
    if found:
        found.sort(key=lambda item: item[:3])
        return [item[3] for item in found[: rules.max_options]]

    # No single dimension is enough: raise several, weakest floor breach first, then the heaviest weight.
    moved = dict(values)
    result = core
    for _ in range(80):
        result = again(new_values=moved)
        if result.label == "GO":
            break
        open_dims = [d for d in DIMENSIONS if moved[d] < 5.0 - EPS]
        if not open_dims:
            break
        breaches = [d for d in FLOOR_DIMENSIONS if moved[d] < rules.floor - EPS]
        pick_dim = (min(breaches, key=lambda d: (moved[d], DIMENSIONS.index(d))) if breaches
                    else max(open_dims, key=lambda d: (weights[d], -DIMENSIONS.index(d))))
        moved[pick_dim] = min(5.0, round(moved[pick_dim] + step, 6))
    if result.label == "GO":
        changes = [f"{d} from {values[d]:g} to {moved[d]:g}" for d in DIMENSIONS if moved[d] != values[d]]
        return [option("Raise " + " and ".join(changes), "score", result)]
    return []


# --------------------------------------------------------------------------- public entry points


def decide(request: VerdictRequest, rules: Rules, rubrics_version: str = "") -> Verdict:
    by_dim: dict[str, DimensionScore] = {}
    for score in request.scores:
        by_dim[score.dimension] = score  # a later entry for the same dimension replaces an earlier one
    by_dim = apply_adjustments(by_dim, request.adjustments, rules)

    missing_dims = [
        d for d in DIMENSIONS if d not in by_dim or by_dim[d].abstained or by_dim[d].score is None
    ]
    values = {d: float(by_dim[d].score) for d in DIMENSIONS if d not in missing_dims}  # type: ignore[arg-type]
    confs = {d: float(by_dim[d].confidence) for d in DIMENSIONS if d not in missing_dims}
    profile = request.profile
    weights = rules.weights_for(profile.goal)

    core = evaluate(values, confs, missing_dims, profile.total_hours, request.facts, weights, profile.goal, rules)
    options = go_options(
        core, values, confs, missing_dims, profile.total_hours,
        profile.weeks_available * profile.team_size, request.facts, weights, profile.goal, rules,
    )
    return Verdict(
        idea_id=request.idea_id,
        version=request.version,
        run_id=request.run_id,
        verdict=core.label,  # type: ignore[arg-type]
        stability=core.stability,  # type: ignore[arg-type]
        score=core.score,
        confidence=core.confidence,
        gates=core.gates,
        gate_details=core.details,
        weights=dict(weights),
        thresholds={"T_go": rules.t_go, "T_no": rules.t_no, "floor": rules.floor},
        scores=[by_dim[d] for d in DIMENSIONS if d in by_dim],
        weakest_dimension=core.weakest,
        what_would_make_go=options,
        sensitivity=core.sensitivity,
        versions={"engine": rules.engine_version, "rubrics": rubrics_version, "profile_weights": rules.weights_version},
        reasons=core.reasons,
        missing=core.missing,
    )


def apply_change(base: VerdictRequest, change: WhatIfChange) -> VerdictRequest:
    """Build the request for a hypothetical next version. Nothing is stored here."""
    scores = list(base.scores)
    if change.dimension is not None and change.new_score is not None:
        scores = [
            s.model_copy(update={"score": change.new_score, "abstained": False}) if s.dimension == change.dimension else s
            for s in scores
        ]
    profile_updates = {
        key: value
        for key, value in (
            ("hours_per_week", change.hours_per_week),
            ("weeks_available", change.weeks_available),
            ("team_size", change.team_size),
        )
        if value is not None
    }
    facts = base.facts
    if change.effort_hours is not None:
        facts = facts.model_copy(update={"effort_hours": change.effort_hours})
    return base.model_copy(update={
        "scores": scores,
        "profile": base.profile.model_copy(update=profile_updates),
        "facts": facts,
        "version": base.version + 1,
    })
