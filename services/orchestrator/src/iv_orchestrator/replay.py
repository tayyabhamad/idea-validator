"""Replay a run from its stored trace: `python -m iv_orchestrator.replay <run_id>`.

The command fetches the trace from the AgenticOps service, takes the run's start request, the
user's answers and approvals, and the recorded response of every service call, and runs the
same workflow code again. No service is called: a transport hands back what was recorded.
It then prints whether the replayed run ends with the same verdict as the recorded one.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ivcommon import clients
from ivcommon.clients import LLMOutputError, ServiceError
from ivcommon.schemas import RunEvent, RunStart, TraceRecord
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import Budgets, load_budgets
from .runtime import Runtime, result_summary
from .services import AGENT, TOOL_PREFIX, request_key, tool_name


class SilentTracer(Tracer):
    """Counts steps locally and sends nothing anywhere: a replay must not add to the trace it reads."""

    def __init__(self) -> None:
        super().__init__("orchestrator-replay")
        self._steps = itertools.count(1)

    async def next_step(self, run_id: str) -> int:
        return next(self._steps)

    async def emit(self, record: TraceRecord) -> None:
        return None

    async def event(self, run_id: str, event: RunEvent) -> None:
        return None


@dataclass
class _Recorded:
    output: dict[str, Any]
    used: bool = False


class ReplayTransport:
    """Answers a service call from the recorded `tool_call` of the same request.

    A request the recording does not hold in that form is still answered, from the next unused
    recording of the same endpoint, but it is listed in `diverged`: the replay then no longer
    follows the recorded run, and the report says so instead of claiming a match.
    """

    def __init__(self, records: list[TraceRecord]) -> None:
        self._exact: dict[tuple[str, str], list[_Recorded]] = {}
        self._by_tool: dict[str, list[_Recorded]] = {}
        self.served = 0
        self.diverged: list[str] = []
        self.misses: list[str] = []
        for record in records:
            tool = record.tool or ""
            if record.kind != "tool_call" or not tool.startswith(TOOL_PREFIX + ":") or not isinstance(record.output, dict):
                continue
            key = str(record.input.get("key", "")) if isinstance(record.input, dict) else ""
            recorded = _Recorded(record.output)
            self._exact.setdefault((tool, key), []).append(recorded)
            self._by_tool.setdefault(tool, []).append(recorded)

    def _take(self, tool: str, key: str) -> _Recorded | None:
        same_request = self._exact.get((tool, key), [])
        for recorded in same_request:
            if not recorded.used:
                return recorded
        if same_request:
            return same_request[-1]  # the same request again: the last recorded answer still holds
        other = next((recorded for recorded in self._by_tool.get(tool, []) if not recorded.used), None)
        if other is not None:
            self.diverged.append(tool)
        return other

    async def send(
        self, service: str, method: str, path: str, *, body: Any, params: dict[str, Any] | None, timeout: float
    ) -> Any:
        tool = tool_name(service, method, path)
        recorded = self._take(tool, request_key(body, params))
        if recorded is None:
            self.misses.append(tool)
            raise ServiceError(599, f"replay: no recorded response for {method} {service}{path}")
        recorded.used = True
        self.served += 1
        status = int(recorded.output.get("status", 200))
        if status == 200:
            return recorded.output.get("body")
        raise ServiceError(status, str(recorded.output.get("detail") or "recorded failure"))


class ReplayLLM:
    """Returns the recorded answers of the orchestrator's own model calls, in the order they were made."""

    def __init__(self, records: list[TraceRecord]) -> None:
        self._answers = deque(record for record in records if (record.tool or "").startswith("llm:"))

    async def __call__(
        self, *, agent: str, system: str, user: str, schema: type[BaseModel], run_id: str, parent_step: int | None
    ) -> BaseModel:
        if not self._answers:
            raise LLMOutputError("replay: no recorded model answer left")
        record = self._answers.popleft()
        if record.error or record.output is None:
            raise LLMOutputError(f"replay: the recorded model call failed: {record.error}")
        return schema.model_validate(record.output)


@dataclass
class ReplayReport:
    run_id: str
    kind: str
    records: int
    served: int
    status: str
    original: dict[str, Any] | None
    replayed: dict[str, Any]
    misses: list[str] = field(default_factory=list)
    diverged: list[str] = field(default_factory=list)

    @property
    def same_verdict(self) -> bool:
        return self.original is not None and self.original.get("verdicts") == self.replayed.get("verdicts")

    @property
    def matches(self) -> bool:
        """The same verdict, reached by making exactly the recorded requests."""
        return self.same_verdict and not self.diverged and not self.misses

    def text(self) -> str:
        def line(summary: dict[str, Any] | None) -> str:
            verdicts = (summary or {}).get("verdicts") or []
            if not verdicts:
                return "no verdict"
            return "; ".join(
                f"{v.get('verdict')} {v.get('stability')} score={v.get('score')} confidence={v.get('confidence')}"
                + (f" ({v.get('title')})" if len(verdicts) > 1 else "")
                for v in verdicts
            )

        lines = [
            f"run {self.run_id} ({self.kind}): {self.records} trace records, {self.served} service calls replayed",
            f"recorded: {line(self.original)}",
            f"replayed: {line(self.replayed)} (run ended as {self.status})",
        ]
        if self.misses:
            lines.append(f"calls with no recording: {len(self.misses)} ({', '.join(sorted(set(self.misses))[:5])})")
        if self.diverged:
            lines.append(
                f"requests that differ from the recording: {len(self.diverged)} "
                f"({', '.join(sorted(set(self.diverged))[:5])})"
            )
        if self.original is None:
            lines.append("NO MATCH: the recorded run has no result to compare with (it did not finish)")
        elif self.matches:
            lines.append("MATCH: the replay reproduces the final verdict")
        elif self.same_verdict:
            lines.append("NO MATCH: the verdict is the same, but the replay did not make the recorded requests")
        else:
            lines.append("NO MATCH: the replay ends with a different verdict")
        return "\n".join(lines)


async def replay(records: list[TraceRecord], budgets: Budgets | None = None) -> ReplayReport:
    """Run the recorded run again from its trace, with no service call."""
    mine = sorted((record for record in records if record.agent == AGENT), key=lambda record: record.step_id)
    started = next((record for record in mine if record.tool == "run_start"), None)
    if started is None:
        raise ValueError("the trace has no run_start record from the orchestrator")
    start = RunStart.model_validate(started.input)
    answers = deque(r.input["answers"] for r in mine if r.tool == "answer" and isinstance(r.input, dict))
    approvals = deque(bool(r.output["approved"]) for r in mine if r.tool == "approval" and isinstance(r.output, dict))
    original = next((r.output for r in reversed(mine) if r.tool == "result" and isinstance(r.output, dict)), None)

    transport = ReplayTransport(mine)
    # Each recording is the final outcome of a call, after its retries, so the replay does not retry.
    limits = (budgets or load_budgets()).with_limits(agent_retries=0, retry_backoff_s=0.0)
    runtime = Runtime(budgets=limits, tracer=SilentTracer(), transport=transport, llm=ReplayLLM(mine))
    await runtime.start(start)
    status = await runtime.wait(start.run_id)
    while status.status in ("waiting_answer", "waiting_approval"):
        if status.status == "waiting_answer" and answers:
            await runtime.answer(start.run_id, answers.popleft())
        elif status.status == "waiting_approval" and approvals:
            await runtime.approve(start.run_id, approvals.popleft())
        else:
            break  # the recorded run stopped here too
        status = await runtime.wait(start.run_id)
    return ReplayReport(
        run_id=start.run_id, kind=start.kind, records=len(records), served=transport.served, status=status.status,
        original=original, replayed=result_summary(start.kind, status.result), misses=transport.misses,
        diverged=transport.diverged,
    )


async def load_trace(run_id: str, trace_file: str | None = None) -> list[TraceRecord]:
    if trace_file:
        lines = Path(trace_file).read_text(encoding="utf-8").splitlines()
        return [TraceRecord.model_validate(json.loads(line)) for line in lines if line.strip()]
    raw = await clients.get(f"{settings.agentops_url}/runs/{run_id}/trace", timeout=30.0)
    return [TraceRecord.model_validate(item) for item in raw or []]


async def run(run_id: str, trace_file: str | None = None) -> int:
    try:
        records = await load_trace(run_id, trace_file)
        report = await replay(records)
    except (ServiceError, ValueError, OSError) as exc:
        print(f"replay of {run_id} failed: {exc}", file=sys.stderr)
        return 2
    print(report.text())
    return 0 if report.matches else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m iv_orchestrator.replay",
        description="Re-run a recorded run from its trace, without calling any service, and compare the verdict.",
    )
    parser.add_argument("run_id")
    parser.add_argument("--trace-file", help="read the trace from a JSONL file instead of the AgenticOps service")
    args = parser.parse_args(argv)
    return asyncio.run(run(args.run_id, args.trace_file))


if __name__ == "__main__":
    raise SystemExit(main())
