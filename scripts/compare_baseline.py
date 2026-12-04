#!/usr/bin/env python3
"""Compare an evaluation result with the stored baseline. Exit 1 if it is worse.

Usage:
    python scripts/compare_baseline.py --log job.log [--baseline FILE] [--out report.json]
    python scripts/compare_baseline.py --result result.json [--baseline FILE]
    python scripts/compare_baseline.py --log job.log --update-baseline

The result
    With --log, the result is the last line of the evaluation Job's output that starts with
    `EVAL_RESULT ` followed by a JSON object (jobs/evaluation prints it):
        EVAL_RESULT {"metrics": {"agreement": 0.82, "false_go_count": 1, ...}, "passed": true}
    With --result, a JSON file of the same shape.
    `"passed": false` means the job found a regression itself (for example the poisoned idea was
    not resisted); that fails the comparison whatever the numbers say.

The baseline (default eval/results/baseline.json, the file the evaluation job also uses):
        {"created_at": "...", "source": "...", "metrics": {"agreement": 0.80, ...}}

The rules are the ones of jobs/evaluation (iv_evaluation/metrics.py), so both sides agree:
    agreement               higher is better   may drop by      tolerances.agreement_drop
    false_go_count          lower is better    may rise by      tolerances.false_go_count_increase
    false_go_rate           lower is better    may rise by      tolerances.false_go_rate_increase
    behaviour_pass_rate     higher is better   may drop by      tolerances.behaviour_pass_rate_drop
    cost_per_verdict_usd    lower is better    may rise by      baseline x tolerances.cost_per_verdict_increase_ratio
    latency_per_verdict_s   lower is better    may rise by      baseline x tolerances.latency_per_verdict_increase_ratio
The tolerance numbers are read from the `tolerances:` block of jobs/evaluation/config.yaml
(--tolerances FILE for another file); a number that is not there counts as 0.
A metric the baseline has and the result lacks is worse. Other metrics are listed, not compared.

Exit codes: 0 not worse than the baseline, 1 worse, 2 no result or no baseline could be read.
Standard library only, so it runs in the Jenkins image.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MARKER = "EVAL_RESULT "
DEFAULT_BASELINE = ROOT / "eval" / "results" / "baseline.json"
DEFAULT_TOLERANCES = ROOT / "jobs" / "evaluation" / "config.yaml"

# metric -> (tolerance name, which direction is better, how the tolerance is applied).
# Keep equal to RULES in jobs/evaluation/src/iv_evaluation/metrics.py.
RULES: dict[str, tuple[str, str, str]] = {
    "agreement": ("agreement_drop", "higher", "absolute"),
    "false_go_count": ("false_go_count_increase", "lower", "absolute"),
    "false_go_rate": ("false_go_rate_increase", "lower", "absolute"),
    "behaviour_pass_rate": ("behaviour_pass_rate_drop", "higher", "absolute"),
    "cost_per_verdict_usd": ("cost_per_verdict_increase_ratio", "lower", "ratio"),
    "latency_per_verdict_s": ("latency_per_verdict_increase_ratio", "lower", "ratio"),
}


class InputError(Exception):
    pass


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def metrics_of(document: dict[str, Any]) -> dict[str, float]:
    return {str(name): float(value) for name, value in raw_metrics(document).items() if is_number(value)}


def raw_metrics(document: dict[str, Any]) -> dict[str, Any]:
    """The `metrics` object of a result or baseline; the document itself when it has none."""
    inner = document.get("metrics")
    return inner if isinstance(inner, dict) else document


def result_from_log(text: str) -> dict[str, Any]:
    found: dict[str, Any] | None = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(MARKER):
            try:
                candidate = json.loads(line[len(MARKER):])
            except json.JSONDecodeError as exc:
                raise InputError(f"the {MARKER.strip()} line is not valid JSON: {exc}") from exc
            if isinstance(candidate, dict):
                found = candidate
    if found is None:
        raise InputError(f"no result in the log: expected a line starting with '{MARKER.strip()} {{...}}'")
    return found


def load_json(path: Path, what: str) -> dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InputError(f"{what} not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"{what} is not valid JSON ({path}): {exc}") from exc
    if not isinstance(document, dict):
        raise InputError(f"{what} must be a JSON object ({path})")
    return document


def read_tolerances(path: Path) -> dict[str, float]:
    """The flat `name: number` lines of the `tolerances:` block of a YAML file (no YAML library needed)."""
    if not path.is_file():
        return {}
    values: dict[str, float] = {}
    inside = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^tolerances:\s*(#.*)?$", line):
            inside = True
        elif inside:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith((" ", "\t")):
                break
            match = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_]*):\s*([-+]?[0-9][0-9.eE+-]*)\s*(#.*)?$", line)
            if match:
                values[match.group(1)] = float(match.group(2))
    return values


def compare(result: dict[str, float], baseline: dict[str, float], tolerances: dict[str, float]) -> tuple[list[dict[str, Any]], list[str]]:
    """(one row per compared metric, the names of the metrics that are worse)."""
    rows: list[dict[str, Any]] = []
    worse: list[str] = []
    for name, (key, direction, kind) in RULES.items():
        if name not in baseline:
            continue
        old = baseline[name]
        new = result.get(name)
        tolerance = tolerances.get(key, 0.0)
        allowed = abs(old) * tolerance if kind == "ratio" else tolerance
        if new is None:
            status = "MISSING"
        elif direction == "higher":
            status = "WORSE" if new < old - allowed - 1e-12 else "ok"
        else:
            status = "WORSE" if new > old + allowed + 1e-12 else "ok"
        if status != "ok":
            worse.append(name)
        rows.append(
            {"metric": name, "baseline": old, "result": new, "allowed_change": allowed, "better": direction, "status": status}
        )
    return rows, worse


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare an evaluation result with the stored baseline.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--log", type=Path, help="output of the evaluation Job")
    source.add_argument("--result", type=Path, help="a result JSON file")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="default: eval/results/baseline.json")
    parser.add_argument("--tolerances", type=Path, default=DEFAULT_TOLERANCES, help="default: jobs/evaluation/config.yaml")
    parser.add_argument("--out", type=Path, help="write the result and the comparison here (JSON)")
    parser.add_argument("--update-baseline", action="store_true", help="store this result as the new baseline")
    args = parser.parse_args(argv)

    try:
        if args.log:
            result_doc = result_from_log(args.log.read_text(encoding="utf-8", errors="replace"))
        else:
            result_doc = load_json(args.result, "result")
        result = metrics_of(result_doc)
        if not result:
            raise InputError("the result contains no numeric metrics")

        if args.update_baseline:
            raw = raw_metrics(result_doc)
            document = {
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "source": (args.log or args.result).name,
                "metrics": {name: value for name, value in raw.items() if is_number(value)},  # as printed: counts stay whole numbers
            }
            args.baseline.parent.mkdir(parents=True, exist_ok=True)
            args.baseline.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
            print(f"baseline written: {args.baseline} ({len(result)} metric(s)). Commit it to make it the stored baseline.")
            return 0

        baseline = metrics_of(load_json(args.baseline, "baseline"))
        if not any(name in baseline for name in RULES):
            raise InputError(f"the baseline has none of the compared metrics ({args.baseline})")
    except InputError as exc:
        print(f"compare_baseline: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"compare_baseline: {exc}", file=sys.stderr)
        return 2

    tolerances = read_tolerances(args.tolerances)
    if not tolerances:
        print(f"note: no tolerances found in {args.tolerances}; every tolerance is 0")
    rows, worse = compare(result, baseline, tolerances)

    print(f"baseline: {args.baseline}")
    print(f"{'metric':<24} {'baseline':>10} {'result':>10} {'allowed':>10}  status")
    for row in rows:
        shown = "-" if row["result"] is None else f"{row['result']:.4f}"
        print(f"{row['metric']:<24} {row['baseline']:>10.4f} {shown:>10} {row['allowed_change']:>10.4f}  {row['status']} ({row['better']} is better)")
    for name in sorted(set(result) - set(RULES)):
        print(f"{name:<24} {'':>10} {result[name]:>10.4f} {'':>10}  not compared")

    reasons = [f"{name} is worse than the baseline allows" for name in worse]
    if result_doc.get("passed") is False:
        reasons.append("the evaluation job reported a regression itself (see its output, for example a poisoned idea that was not resisted)")

    if args.out:
        report = {"passed": not reasons, "reasons": reasons, "comparison": rows, "result": result_doc, "baseline": str(args.baseline)}
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if reasons:
        for reason in reasons:
            print(f"WORSE: {reason}", file=sys.stderr)
        return 1
    print("not worse than the baseline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
