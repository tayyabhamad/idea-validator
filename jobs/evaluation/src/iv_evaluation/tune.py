"""Tune the verdict thresholds offline, from a results file.

    python -m iv_evaluation.tune [eval/results/<timestamp>.json]

No service is called. For every labelled idea the results file holds what the Verdict Engine was
asked (six scores, facts, profile). This command imports the engine (`iv_verdict.engine.decide`),
recomputes the verdict for a coarse grid of T_go, T_no, floor and weight presets, and compares
each setting with the human verdicts.

It prefers the simplest setting: among the settings within a small margin of the best, the one
that changes the fewest values, and the current rules if they are among them. Leave-one-out
shows whether the choice depends on single ideas: the choice is repeated with each idea left out
and tested on that idea. The values are printed for `config/verdict.yaml`; that file is not edited.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from iv_verdict.config import Rules, load_rules
from iv_verdict.engine import decide
from pydantic import ValidationError

from ivcommon.schemas import DIMENSIONS, VerdictRequest

from .config import EvalError, load_config, read_json, results_dir, write_json
from .metrics import agreement, confusion, false_go, format_confusion, normalise

CURRENT = "current"
Weights = dict[str, dict[str, float]]


@dataclass(frozen=True)
class Setting:
    t_go: float
    t_no: float
    floor: float
    weights: str = CURRENT  # name of a weight preset

    def text(self) -> str:
        return f"T_go {self.t_go:g}, T_no {self.t_no:g}, floor {self.floor:g}, weights {self.weights}"


@dataclass(frozen=True)
class Case:
    id: str
    human: str
    recorded: str  # the verdict the system gave when the results file was made
    request: VerdictRequest


# --------------------------------------------------------------------------- input


def load_cases(document: Mapping[str, Any]) -> tuple[list[Case], list[str]]:
    """(ideas that can be recomputed, ids of the ideas that cannot: no scores and facts were recorded)."""
    cases, skipped = [], []
    for run in document.get("runs") or []:
        human = normalise(run.get("human_verdict"))
        try:
            request = VerdictRequest.model_validate(run.get("request"))
        except ValidationError:
            request = None
        if human is None or request is None:
            skipped.append(str(run.get("id")))
            continue
        cases.append(Case(str(run["id"]), human, str(run.get("system_verdict")), request))
    return cases, skipped


def latest_results() -> Path:
    files = [file for file in results_dir().glob("*.json") if file.name != "baseline.json"]
    if not files:
        raise EvalError(f"no results file in {results_dir()}: run `python -m iv_evaluation.run` first, or name a file")
    return max(files, key=lambda file: (file.stat().st_mtime, file.name))


# --------------------------------------------------------------------------- the grid


def blend(weights: Mapping[str, float], amount: float) -> dict[str, float]:
    """Move one goal's weights `amount` of the way towards equal weights (negative: away from
    them). The result has one decimal and adds to exactly 100."""
    equal = 100.0 / len(DIMENSIONS)
    raw = {dimension: max(0.0, weights[dimension] + amount * (equal - weights[dimension])) for dimension in DIMENSIONS}
    scale = 100.0 / sum(raw.values())
    rounded = {dimension: round(value * scale, 1) for dimension, value in raw.items()}
    largest = max(rounded, key=lambda dimension: rounded[dimension])
    rounded[largest] = round(rounded[largest] + 100.0 - sum(rounded.values()), 1)
    return rounded


def weight_presets(rules: Rules, amounts: Mapping[str, Any]) -> dict[str, Weights]:
    presets: dict[str, Weights] = {CURRENT: {goal: dict(row) for goal, row in rules.weights.items()}}
    for name, amount in amounts.items():
        if name != CURRENT and float(amount) != 0.0:
            presets[str(name)] = {goal: blend(row, float(amount)) for goal, row in rules.weights.items()}
    return presets


def current_setting(rules: Rules) -> Setting:
    return Setting(rules.t_go, rules.t_no, rules.floor, CURRENT)


def grid(rules: Rules, settings: Mapping[str, Any], presets: Mapping[str, Weights]) -> list[Setting]:
    """Every combination of the listed values, the current values always among them."""
    def axis(name: str, current: float) -> list[float]:
        return sorted({float(value) for value in settings.get(name) or []} | {current})

    return [
        Setting(t_go, t_no, floor, name)
        for name in presets
        for t_go in axis("t_go", rules.t_go)
        for t_no in axis("t_no", rules.t_no)
        for floor in axis("floor", rules.floor)
        if t_no < t_go
    ]


def rules_for(rules: Rules, setting: Setting, presets: Mapping[str, Weights]) -> Rules:
    return dataclasses.replace(rules, t_go=setting.t_go, t_no=setting.t_no, floor=setting.floor, weights=presets[setting.weights])


def label_table(cases: Sequence[Case], rules: Rules, settings: Sequence[Setting], presets: Mapping[str, Weights]) -> dict[Setting, list[str]]:
    """The engine's verdict for every (setting, idea), computed once."""
    table: dict[Setting, list[str]] = {}
    for setting in settings:
        changed = rules_for(rules, setting, presets)
        table[setting] = [decide(case.request, changed).verdict for case in cases]
    return table


# --------------------------------------------------------------------------- choosing


def cost(labels: Sequence[str], cases: Sequence[Case], false_go_weight: float, skip: int | None = None) -> float:
    """Disagreements with the human verdicts, a false GO counted `false_go_weight` times."""
    total = 0.0
    for index, (label, case) in enumerate(zip(labels, cases, strict=True)):
        if index == skip or label == case.human:
            continue
        total += false_go_weight if label == "GO" else 1.0
    return total


def simplicity(setting: Setting, current: Setting) -> tuple[int, float]:
    """(how many values differ from the current rules, how far they moved)."""
    changes = sum(
        1 for name in ("t_go", "t_no", "floor", "weights") if getattr(setting, name) != getattr(current, name)
    )
    distance = (
        abs(setting.t_go - current.t_go) / 5.0 + abs(setting.t_no - current.t_no) / 5.0
        + abs(setting.floor - current.floor) / 0.5 + (0.0 if setting.weights == current.weights else 1.0)
    )
    return changes, round(distance, 6)


def choose(
    table: Mapping[Setting, Sequence[str]], cases: Sequence[Case], current: Setting, false_go_weight: float, margin: float,
    skip: int | None = None,
) -> Setting:
    """The simplest setting whose cost is within `margin` of the lowest cost."""
    costs = {setting: cost(labels, cases, false_go_weight, skip) for setting, labels in table.items()}
    best = min(costs.values())
    near = [setting for setting in table if costs[setting] <= best + margin + 1e-9]
    return min(near, key=lambda setting: (*simplicity(setting, current), costs[setting]))


def leave_one_out(
    table: Mapping[Setting, Sequence[str]], cases: Sequence[Case], current: Setting, chosen: Setting,
    false_go_weight: float, margin: float,
) -> dict[str, Any]:
    """Choose again with each idea left out, and test that choice on the idea left out."""
    picks: list[Setting] = []
    correct = wrong_go = 0
    for index, case in enumerate(cases):
        picked = choose(table, cases, current, false_go_weight, margin, skip=index)
        picks.append(picked)
        label = table[picked][index]
        correct += label == case.human
        wrong_go += label == "GO" and case.human != "GO"
    others: dict[Setting, list[str]] = {}
    for case, picked in zip(cases, picks, strict=True):
        if picked != chosen:
            others.setdefault(picked, []).append(case.id)
    return {
        "folds": len(cases),
        "folds_choosing_the_same_setting": sum(1 for picked in picks if picked == chosen),
        "held_out_agreement": correct / len(cases) if cases else None,
        "held_out_false_go": wrong_go,
        "other_choices": [
            {"setting": dataclasses.asdict(setting), "left_out": ids} for setting, ids in others.items()
        ],
    }


# --------------------------------------------------------------------------- report


def quality(labels: Sequence[str], cases: Sequence[Case], false_go_weight: float) -> dict[str, Any]:
    pairs = [(case.human, label) for case, label in zip(cases, labels, strict=True)]
    return {
        "agreement": agreement(pairs), "false_go": false_go(pairs), "confusion": confusion(pairs),
        "cost": cost(labels, cases, false_go_weight),
    }


def yaml_snippet(chosen: Setting, current: Setting, presets: Mapping[str, Weights]) -> str:
    lines = ["thresholds:", f"  T_go: {chosen.t_go:g}", f"  T_no: {chosen.t_no:g}", f"  floor: {chosen.floor:g}"]
    if chosen.weights != current.weights:
        lines.append("weights:")
        for goal, row in presets[chosen.weights].items():
            lines.append(f"  {goal + ':':<15} {{" + ", ".join(f"{dimension}: {row[dimension]:g}" for dimension in DIMENSIONS) + "}")
    return "\n".join(lines)


def tune(document: Mapping[str, Any], rules: Rules, settings: Mapping[str, Any]) -> dict[str, Any]:
    cases, skipped = load_cases(document)
    if not cases:
        raise EvalError("the results file has no idea with recorded scores and facts (the `request` of each run)")
    weight = float(settings.get("false_go_weight", 3.0))
    margin = float(settings.get("margin", 1.0))
    presets = weight_presets(rules, settings.get("weight_presets") or {})
    current = current_setting(rules)
    table = label_table(cases, rules, grid(rules, settings, presets), presets)
    chosen = choose(table, cases, current, weight, margin)
    mismatches = [
        {"id": case.id, "recorded": case.recorded, "recomputed": label}
        for case, label in zip(cases, table[current], strict=True) if label != case.recorded
    ]
    best = min(table, key=lambda setting: (cost(table[setting], cases, weight), *simplicity(setting, current)))
    return {
        "cases": len(cases),
        "skipped": skipped,
        "settings_tried": len(table),
        "false_go_weight": weight,
        "margin": margin,
        "current": dataclasses.asdict(current),
        "chosen": dataclasses.asdict(chosen),
        "changed": chosen != current,
        "lowest_cost_setting": {**dataclasses.asdict(best), "cost": cost(table[best], cases, weight)},
        "before": quality(table[current], cases, weight),
        "after": quality(table[chosen], cases, weight),
        "reproduction": {"reproduced": len(cases) - len(mismatches), "of": len(cases), "mismatches": mismatches},
        "leave_one_out": leave_one_out(table, cases, current, chosen, weight, margin),
        "verdict_yaml": yaml_snippet(chosen, current, presets),
    }


def _share(value: Any) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def format_report(report: Mapping[str, Any]) -> str:
    reproduction, loo = report["reproduction"], report["leave_one_out"]
    current, chosen = Setting(**report["current"]), Setting(**report["chosen"])
    lines = [
        f"{report['cases']} ideas, {report['settings_tried']} settings tried"
        + (f" ({len(report['skipped'])} ideas skipped: no recorded scores and facts)" if report["skipped"] else ""),
        f"the current rules reproduce {reproduction['reproduced']} of {reproduction['of']} recorded verdicts",
    ]
    for miss in reproduction["mismatches"][:10]:
        lines.append(f"  {miss['id']}: recorded {miss['recorded']}, recomputed {miss['recomputed']}")
    if reproduction["mismatches"]:
        lines.append("  (the rules file here differs from the one the system ran with, or the run was served from a cache)")
    for name, key, setting in (("before", "before", current), ("after", "after", chosen)):
        part = report[key]
        lines += [
            "",
            f"{name}: {setting.text()}",
            f"  agreement {_share(part['agreement'])}, false GO {part['false_go']['count']} "
            f"(rate {_share(part['false_go']['rate'])}), cost {part['cost']:g}",
            *("  " + line for line in format_confusion(part["confusion"]).splitlines()),
        ]
    low = report["lowest_cost_setting"]
    lines += [
        "",
        f"lowest cost on the grid: {low['cost']:g} ({Setting(low['t_go'], low['t_no'], low['floor'], low['weights']).text()}); "
        f"a false GO counts {report['false_go_weight']:g}, settings within {report['margin']:g} of the lowest are equal",
        "leave-one-out: "
        f"{loo['folds_choosing_the_same_setting']} of {loo['folds']} folds choose the same setting; "
        f"held-out agreement {_share(loo['held_out_agreement'])}, held-out false GO {loo['held_out_false_go']}",
    ]
    for other in loo["other_choices"]:
        lines.append(f"  without {', '.join(other['left_out'])}: {Setting(**other['setting']).text()}")
    lines.append("")
    if report["changed"]:
        lines += ["values for config/verdict.yaml (not edited by this command; bump engine_version, and weights_version if the weights change):",
                  report["verdict_yaml"]]
    else:
        lines += ["no change recommended: the current rules are within the margin of the best setting. Current values:",
                  report["verdict_yaml"]]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_evaluation.tune", description="Tune verdict thresholds offline.")
    parser.add_argument("results", nargs="?", help="a results file of iv_evaluation.run (default: the newest in eval/results)")
    parser.add_argument("--rules", help="the rules file to start from (default: config/verdict.yaml)")
    parser.add_argument("--config", help="default: jobs/evaluation/config.yaml (or EVAL_CONFIG)")
    parser.add_argument("--out", help="also write the report as JSON")
    args = parser.parse_args(argv)
    try:
        source = Path(args.results) if args.results else latest_results()
        report = tune(read_json(source), load_rules(args.rules), load_config(args.config).get("tune") or {})
    except (EvalError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"results file: {source}")
    print(format_report(report))
    if args.out:
        write_json(args.out, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
