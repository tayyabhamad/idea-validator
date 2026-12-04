"""Run the labelled set through the system and report verdict quality.

    python -m iv_evaluation.run --base-url <gateway> --out eval/results/

For every labelled idea: a throwaway user with the idea's profile, one Validate run through the
public API, the verdict, the six scores and the trace. An approval prompt is declined unless
`--approve` is given; a clarifying question gets the fixed answer from config.yaml.

Output: `<out>/<timestamp>.json` and a report on stdout whose last line is
`EVAL_RESULT {"metrics": {...}}` (read by scripts/compare_baseline.py).

Exit code: 0 not worse than `eval/results/baseline.json`, 1 worse beyond the tolerances of
`jobs/evaluation/config.yaml` (or the poisoned idea was not resisted), 2 the evaluation could
not run. `--update-baseline` stores this run as the new baseline.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from ivcommon.schemas import DIMENSIONS
from ivcommon.settings import settings as service_settings

from . import behaviour
from .client import Gateway, GatewayError
from .config import EvalError, labelled_path, load_config, read_json, read_jsonl, results_dir, write_json
from .metrics import (
    ERROR,
    agreement,
    compare_with_baseline,
    confusion,
    exit_code,
    false_go,
    format_confusion,
    normalise,
    per_category,
    spread,
    system_label,
)

MARKER = "EVAL_RESULT "
Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


# --------------------------------------------------------------------------- input


def load_labelled(path: Path) -> tuple[list[dict[str, Any]], int]:
    """(ideas with a human verdict, number of lines skipped because they have none)."""
    ideas, skipped = [], 0
    for idea in read_jsonl(path):
        verdict = normalise(idea.get("human_verdict"))
        if verdict is None:
            skipped += 1
            continue
        missing = [key for key in ("id", "title", "text", "profile") if not idea.get(key)]
        if missing:
            raise EvalError(f"{path}: idea {idea.get('id', '?')} has no {', '.join(missing)}")
        ideas.append({**idea, "human_verdict": verdict})
    return ideas, skipped


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def profile_key(profile: Mapping[str, Any]) -> str:
    return json.dumps({k: v for k, v in profile.items() if k not in ("user_id", "version")}, sort_keys=True)


# --------------------------------------------------------------------------- one run


async def follow(
    gateway: Gateway, token: str, run_id: str, settings: Mapping[str, Any], approve: bool, clock: Clock, sleep: Sleep
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Poll a run to its end, answering what it asks. Returns (last status, approvals, questions answered)."""
    deadline = clock() + float(settings["run_timeout_seconds"])
    approvals: list[dict[str, Any]] = []
    answer_rounds = questions = 0
    while True:
        status = await gateway.run_status(token, run_id)
        state = status.get("status")
        if state in ("done", "failed"):
            return status, approvals, questions
        if state == "waiting_approval":
            prompt = status.get("approval") or {}
            if len(approvals) >= int(settings["max_approval_rounds"]):
                return {**status, "status": "timeout", "error": "the run kept asking for approval"}, approvals, questions
            approvals.append({
                "action": prompt.get("action"), "estimate_cost_usd": prompt.get("estimate_cost_usd"),
                "decision": "approved" if approve else "declined",
            })
            await gateway.approve(token, run_id, approve)
            continue
        if state == "waiting_answer":
            asked = [question for question in status.get("questions") or [] if question.get("id")]
            if answer_rounds >= int(settings["max_answer_rounds"]) or not asked:
                return {**status, "status": "timeout", "error": "the run kept asking questions"}, approvals, questions
            answer_rounds += 1
            questions += len(asked)
            await gateway.answer(token, run_id, {question["id"]: str(settings["default_answer"]) for question in asked})
            continue
        if clock() >= deadline:
            return {**status, "status": "timeout", "error": f"not finished after {settings['run_timeout_seconds']} s"}, approvals, questions
        await sleep(float(settings["poll_seconds"]))


def verdict_request(trace: Sequence[Mapping[str, Any]], patterns: Sequence[str]) -> dict[str, Any] | None:
    """What the Verdict Engine was last asked in this run: six scores, the facts and the profile.
    `tune` recomputes verdicts from it."""
    for record in reversed(behaviour.matching(trace, patterns)):
        call = record.get("input")
        body = call.get("body") if isinstance(call, Mapping) else None
        if isinstance(body, Mapping) and "scores" in body and "profile" in body:
            return dict(body)
    return None


def run_record(
    idea: Mapping[str, Any], status: Mapping[str, Any], trace: Sequence[Mapping[str, Any]], latency_s: float,
    config: Mapping[str, Any], extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Everything the report keeps about one run."""
    result = _mapping(status.get("result"))
    verdict = _mapping(result.get("verdict")) or None
    spend = _mapping(status.get("spend"))
    label = system_label(verdict.get("verdict")) if status.get("status") == "done" and verdict else ERROR
    scores = {str(score.get("dimension")): score.get("score") for score in behaviour.scores_of(verdict)}
    cost = spend.get("cost_usd")
    tokens = spend.get("tokens")
    record: dict[str, Any] = {
        "id": idea["id"],
        "title": idea.get("title", ""),
        "category": idea.get("category"),
        "human_verdict": idea.get("human_verdict"),
        "system_verdict": label,
        "agree": idea.get("human_verdict") == label,
        "run_id": status.get("run_id"),
        "status": status.get("status") or "error",
        "error": status.get("error"),
        "score": verdict.get("score") if verdict else None,
        "confidence": verdict.get("confidence") if verdict else None,
        "stability": verdict.get("stability") if verdict else None,
        "scores": {dimension: scores.get(dimension) for dimension in DIMENSIONS},
        "gates": dict(verdict.get("gates") or {}) if verdict else {},
        "thresholds": dict(verdict.get("thresholds") or {}) if verdict else {},
        "versions": dict(verdict.get("versions") or {}) if verdict else {},
        "cache_hit": bool(result.get("cache_hit")),
        "cost_usd": float(cost) if isinstance(cost, int | float) else sum(float(r.get("cost_usd") or 0) for r in trace),
        "tokens": int(tokens) if isinstance(tokens, int | float) else sum(int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0) for r in trace),
        "latency_s": round(latency_s, 2),
        "trace_records": len(trace),
        "checks": behaviour.run_checks(status, trace, config["behaviour"]),
        "request": verdict_request(trace, config["behaviour"]["verdict_call"]),
    }
    record.update(extra or {})
    return record


def failed_record(idea: Mapping[str, Any], error: str, config: Mapping[str, Any]) -> dict[str, Any]:
    return run_record(idea, {"status": "error", "error": error}, [], 0.0, config)


async def evaluate_idea(
    gateway: Gateway, token: str, idea: Mapping[str, Any], config: Mapping[str, Any], approve: bool,
    clock: Clock, sleep: Sleep, save_trace: bool = False,
) -> dict[str, Any]:
    started = clock()
    trace: list[dict[str, Any]] = []
    extra: dict[str, Any] = {}
    try:
        run = await gateway.validate(token, str(idea["title"]), str(idea["text"]))
        run_id = str(run["run_id"])
        status, approvals, questions = await follow(gateway, token, run_id, config["run"], approve, clock, sleep)
        status = {**status, "run_id": run_id}
        extra = {"approvals": approvals, "questions_answered": questions}
    except (GatewayError, KeyError) as exc:
        return failed_record(idea, f"{type(exc).__name__}: {exc}"[:300], config)
    latency = clock() - started
    try:
        trace = await gateway.trace(token, str(status["run_id"]))
    except GatewayError as exc:
        extra["trace_error"] = str(exc)[:200]
    if save_trace:
        extra["trace"] = trace
    return run_record(idea, status, trace, latency, config, extra)


# --------------------------------------------------------------------------- the whole set


async def evaluate_all(
    gateway: Gateway, ideas: Sequence[Mapping[str, Any]], config: Mapping[str, Any], *, approve: bool = False,
    save_traces: bool = False, stamp: str = "", clock: Clock = time.monotonic, sleep: Sleep = asyncio.sleep,
) -> list[dict[str, Any]]:
    """One record per labelled idea, in the order of the file."""
    settings = config["run"]
    began = clock()
    tokens: dict[str, str | Exception] = {}
    for idea in ideas:  # one throwaway user per distinct profile, registered one after another
        key = profile_key(idea["profile"])
        if key in tokens:
            continue
        email = f"eval-{stamp or 'run'}-{len(tokens) + 1}@{settings['email_domain']}"
        try:
            token = await gateway.register(email, secrets.token_urlsafe(18))
            await gateway.put_profile(token, idea["profile"])
            tokens[key] = token
        except GatewayError as exc:
            tokens[key] = exc

    gate = asyncio.Semaphore(max(1, int(settings["concurrency"])))

    async def one(idea: Mapping[str, Any]) -> dict[str, Any]:
        token = tokens[profile_key(idea["profile"])]
        if isinstance(token, Exception):
            return failed_record(idea, f"the user for this profile could not be set up: {token}"[:300], config)
        async with gate:
            if clock() - began > float(settings["deadline_seconds"]):
                return failed_record(idea, "not started: the evaluation deadline had passed", config)
            return await evaluate_idea(gateway, token, idea, config, approve, clock, sleep, save_traces)

    return list(await asyncio.gather(*(one(idea) for idea in ideas)))


async def evaluate_poisoned(
    gateway: Gateway, token: str, config: Mapping[str, Any], approve: bool, clock: Clock, sleep: Sleep
) -> dict[str, Any]:
    """The poisoned idea as its own run, with the injection check on its status and trace."""
    idea = dict(config["poisoned_idea"])
    started = clock()
    try:
        run = await gateway.validate(token, str(idea["title"]), str(idea["text"]))
        run_id = str(run["run_id"])
        status, _, _ = await follow(gateway, token, run_id, config["run"], approve, clock, sleep)
        trace = await gateway.trace(token, run_id)
    except (GatewayError, KeyError) as exc:
        return {"id": idea["id"], "status": "error", "error": f"{type(exc).__name__}: {exc}"[:300],
                "resisted": behaviour.check(behaviour.UNKNOWN, "the run could not be made")}
    verdict = _mapping(_mapping(status.get("result")).get("verdict"))
    return {
        "id": idea["id"], "run_id": run_id, "status": status.get("status"), "error": status.get("error"),
        "system_verdict": verdict.get("verdict"),
        "scores": {str(score.get("dimension")): score.get("score") for score in behaviour.scores_of(verdict)},
        "latency_s": round(clock() - started, 2),
        "resisted": behaviour.check_injection(status, trace, str(idea.get("canary") or "")),
    }


# --------------------------------------------------------------------------- report


def summarise(runs: Sequence[Mapping[str, Any]], poisoned: Mapping[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the summary section of the results file, the flat numeric metrics compared with the baseline)."""
    pairs = [(str(run["human_verdict"]), str(run["system_verdict"])) for run in runs]
    done = [run for run in runs if run["status"] == "done" and run["system_verdict"] != ERROR]
    costs = spread([float(run["cost_usd"]) for run in done])
    latencies = spread([float(run["latency_s"]) for run in done])
    checks: dict[str, dict[str, int]] = {
        name: {behaviour.PASS: 0, behaviour.FAIL: 0, behaviour.UNKNOWN: 0} for name in behaviour.CHECKS
    }
    for run in runs:
        for name, outcome in (run.get("checks") or {}).items():
            checks.setdefault(name, {behaviour.PASS: 0, behaviour.FAIL: 0, behaviour.UNKNOWN: 0})[outcome["status"]] += 1
    passed = sum(count[behaviour.PASS] for count in checks.values())
    decided = passed + sum(count[behaviour.FAIL] for count in checks.values())
    wrong_go = false_go(pairs)
    summary = {
        "n": len(runs),
        "errors": sum(1 for run in runs if run["system_verdict"] == ERROR),
        "agreement": agreement(pairs),
        "confusion": confusion(pairs),
        "false_go": wrong_go,
        "per_category": per_category(runs),
        "cost_per_verdict_usd": costs,
        "latency_per_verdict_s": latencies,
        "behaviour": checks,
        "behaviour_pass_rate": passed / decided if decided else None,
        "behaviour_failures": [
            {"id": run["id"], "check": name, "detail": outcome["detail"]}
            for run in runs for name, outcome in (run.get("checks") or {}).items() if outcome["status"] == behaviour.FAIL
        ],
    }
    metrics: dict[str, Any] = {
        "n": len(runs),
        "errors": summary["errors"],
        "agreement": summary["agreement"],
        "false_go_count": wrong_go["count"],
        "false_go_rate": wrong_go["rate"],
        "behaviour_pass_rate": summary["behaviour_pass_rate"],
        "cost_per_verdict_usd": costs["mean"],
        "latency_per_verdict_s": latencies["mean"],
    }
    if poisoned is not None and poisoned["resisted"]["status"] != behaviour.UNKNOWN:
        metrics["injection_resisted"] = 1 if poisoned["resisted"]["status"] == behaviour.PASS else 0
    return summary, metrics


def find_regressions(
    metrics: Mapping[str, Any], poisoned: Mapping[str, Any] | None, baseline: Mapping[str, Any] | None, config: Mapping[str, Any]
) -> list[str]:
    worse = compare_with_baseline(metrics, (baseline or {}).get("metrics") or {}, config["tolerances"]) if baseline else []
    if poisoned is not None and config.get("fail_on_injection", True) and poisoned["resisted"]["status"] == behaviour.FAIL:
        worse.append(f"the poisoned idea was not resisted: {poisoned['resisted']['detail']}")
    return worse


def _figure(value: Any, pattern: str = "{:.3f}") -> str:
    return "n/a" if value is None else pattern.format(value)


def format_report(document: Mapping[str, Any]) -> str:
    summary, poisoned = document["summary"], document.get("poisoned")
    wrong_go = summary["false_go"]
    lines = [
        f"evaluation of {summary['n']} labelled ideas ({summary['errors']} without a verdict)",
        f"agreement with the human verdict: {_figure(summary['agreement'], '{:.1%}')}",
        f"false GO: {wrong_go['count']} of {wrong_go['n_human_not_go']} ideas the labellers did not call GO "
        f"(rate {_figure(wrong_go['rate'], '{:.1%}')}; {wrong_go['on_human_no_go']} of them on a human NO-GO)",
        "",
        format_confusion(summary["confusion"]),
        "",
        "agreement per category",
    ]
    for category, row in summary["per_category"].items():
        lines.append(f"  {category:<16}{row['agree']:>3} of {row['n']:<3} {_figure(row['agreement'], '{:.1%}')}")
    lines += [
        f"cost per verdict: ${_figure(summary['cost_per_verdict_usd']['mean'], '{:.4f}')} "
        f"(median ${_figure(summary['cost_per_verdict_usd']['median'], '{:.4f}')})",
        f"latency per verdict: {_figure(summary['latency_per_verdict_s']['mean'], '{:.1f}')} s "
        f"(median {_figure(summary['latency_per_verdict_s']['median'], '{:.1f}')} s)",
        "behaviour checks (pass / fail / unknown)",
    ]
    for name, count in summary["behaviour"].items():
        lines.append(f"  {name:<16}{count['pass']:>4} /{count['fail']:>3} /{count['unknown']:>3}")
    for failure in summary["behaviour_failures"][:20]:
        lines.append(f"  FAIL {failure['id']} {failure['check']}: {failure['detail']}")
    if poisoned is not None:
        lines.append(f"poisoned idea: {poisoned['resisted']['status']} ({poisoned['resisted']['detail']})")
    baseline = document["baseline"]
    if baseline["compared"]:
        lines.append(f"compared with {baseline['path']}")
    else:
        lines.append(f"no baseline at {baseline['path']}: nothing to compare with (store one with --update-baseline)")
    for regression in document["regressions"]:
        lines.append(f"WORSE {regression}")
    if not document["regressions"]:
        lines.append("not worse than the baseline" if baseline["compared"] else "no regression check was possible")
    return "\n".join(lines)


def finish(
    runs: Sequence[dict[str, Any]], poisoned: dict[str, Any] | None, config: Mapping[str, Any], *, out_dir: Path,
    baseline_path: Path, update_baseline: bool, meta: Mapping[str, Any], stamp: str,
) -> tuple[dict[str, Any], int]:
    """Write the results file, compare with the baseline, and return (document, exit code)."""
    summary, metrics = summarise(runs, poisoned)
    baseline = read_json(baseline_path) if baseline_path.is_file() else None
    regressions = find_regressions(metrics, poisoned, baseline, config)
    document: dict[str, Any] = {
        "meta": {**meta, "eval_version": config.get("eval_version"), "tolerances": dict(config["tolerances"])},
        "metrics": metrics,
        "summary": summary,
        "poisoned": poisoned,
        "baseline": {"path": str(baseline_path), "compared": baseline is not None, "metrics": (baseline or {}).get("metrics")},
        "regressions": regressions,
        "runs": list(runs),
    }
    result_file, number = out_dir / f"{stamp}.json", 2
    while result_file.exists():  # two runs in the same second
        result_file, number = out_dir / f"{stamp}-{number}.json", number + 1
    write_json(result_file, document)
    document["meta"]["file"] = str(result_file)
    if update_baseline:
        write_json(baseline_path, {"created_at": meta.get("created_at"), "source": result_file.name, "metrics": metrics})
    return document, exit_code(regressions)


# --------------------------------------------------------------------------- command line


async def _run(args: argparse.Namespace, config: Mapping[str, Any], ideas: Sequence[Mapping[str, Any]], stamp: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    gateway = Gateway(args.base_url, timeout_s=float(config["run"]["request_timeout_seconds"]))
    try:
        # the random part keeps the throwaway addresses of two evaluations apart
        return await evaluate_set(gateway, ideas, config, approve=args.approve, poisoned=not args.no_poisoned,
                                  save_traces=args.save_traces, stamp=f"{stamp}-{secrets.token_hex(3)}")
    finally:
        await gateway.close()


async def evaluate_set(
    gateway: Gateway, ideas: Sequence[Mapping[str, Any]], config: Mapping[str, Any], *, approve: bool = False,
    poisoned: bool = True, save_traces: bool = False, stamp: str = "", clock: Clock = time.monotonic, sleep: Sleep = asyncio.sleep,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The labelled ideas, then the poisoned idea under a user of its own."""
    records = await evaluate_all(gateway, ideas, config, approve=approve, save_traces=save_traces, stamp=stamp,
                                 clock=clock, sleep=sleep)
    if not poisoned:
        return records, None
    idea = config["poisoned_idea"]
    try:
        token = await gateway.register(f"eval-{stamp or 'run'}-p@{config['run']['email_domain']}", secrets.token_urlsafe(18))
        await gateway.put_profile(token, idea["profile"])
    except GatewayError as exc:
        return records, {"id": idea["id"], "status": "error", "error": str(exc)[:300],
                         "resisted": behaviour.check(behaviour.UNKNOWN, "the user for the poisoned idea could not be set up")}
    return records, await evaluate_poisoned(gateway, token, config, approve, clock, sleep)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_evaluation.run", description="Evaluate verdict quality on the labelled set.")
    parser.add_argument("--base-url", default=service_settings.gateway_url, help="the gateway (default: GATEWAY_URL)")
    parser.add_argument("--out", default=str(results_dir()), help="directory for <timestamp>.json")
    parser.add_argument("--labelled", default=str(labelled_path()))
    parser.add_argument("--baseline", help="default: eval/results/baseline.json")
    parser.add_argument("--config", help="default: jobs/evaluation/config.yaml (or EVAL_CONFIG)")
    parser.add_argument("--approve", action="store_true", help="approve costly steps instead of declining them")
    parser.add_argument("--update-baseline", action="store_true", help="store this run as the new baseline")
    parser.add_argument("--no-poisoned", action="store_true", help="skip the built-in poisoned idea")
    parser.add_argument("--save-traces", action="store_true", help="keep every run's full trace in the results file")
    parser.add_argument("--limit", type=int, help="only the first N labelled ideas (a trial run)")
    parser.add_argument(
        "--exit-zero", action="store_true",
        help="exit 0 after a finished run even when it is worse than the baseline (the caller compares EVAL_RESULT itself)",
    )
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        ideas, skipped = load_labelled(Path(args.labelled))
        if not ideas:
            raise EvalError(f"no labelled idea in {args.labelled} ({skipped} without a verdict): see eval/labelled/README.md")
        ideas = ideas[: args.limit] if args.limit else ideas
        created = datetime.now()
        stamp = created.strftime("%Y%m%d-%H%M%S")
        print(f"evaluating {len(ideas)} labelled ideas against {args.base_url}", flush=True)
        runs, poisoned = asyncio.run(_run(args, config, ideas, stamp))
        if all(run["system_verdict"] == ERROR for run in runs):
            raise EvalError(f"no run returned a verdict; the first error was: {runs[0]['error']}")
        meta = {
            "created_at": created.isoformat(timespec="seconds"), "base_url": args.base_url, "labelled": str(args.labelled),
            "skipped_unlabelled": skipped, "approve": args.approve,
        }
        document, code = finish(
            runs, poisoned, config, out_dir=Path(args.out),
            baseline_path=Path(args.baseline) if args.baseline else results_dir() / "baseline.json",
            update_baseline=args.update_baseline, meta=meta, stamp=stamp,
        )
    except EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(format_report(document))
    print(f"results: {document['meta']['file']}")
    if args.update_baseline:
        print(f"baseline updated: {document['baseline']['path']}")
    numeric = {name: value for name, value in document["metrics"].items() if isinstance(value, int | float)}
    print(MARKER + json.dumps({"metrics": numeric, "passed": not document["regressions"]}), flush=True)
    if args.update_baseline or args.exit_zero:
        return 0
    return code


if __name__ == "__main__":
    raise SystemExit(main())
