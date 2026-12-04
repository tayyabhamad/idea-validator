"""What the service remembers of each run: small counters taken from its trace records.

A record's input and output can be large (a whole evidence list), so they are not kept in memory.
`RunStats.absorb` reads the few values the summary needs and lets the record go; the full record
stays in the run's trace file.

The record shapes read here are the ones the services write:
  orchestrator  `run_start` (input: the RunStart), `run_status` (output.status), `result`
                (output.verdicts[].verdict), `approval_request`, `approval` (output.approved, .action),
                `svc:profile:GET:/cache/...` (output.body.hit), `svc:critic:POST:/guard/input`
  tool layer    `llm_call` with tool `openrouter` (cache_hit), `sanitiser` (output.removed: rule -> count)
  scouts        `fetch` (cache_hit)
  kb            `search_kb` (cache_hit)
  scorer        `score` (input.dimension, output.fallback, output.abstained)
  critic        `guard.input` (output.allowed)
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

from ivcommon.schemas import TraceRecord

from .index import RunRow

ORCHESTRATOR = "orchestrator"
WAITING = ("waiting_answer", "waiting_approval")
VERDICT_CACHE_TOOL = "svc:profile:GET:/cache/"
GUARD_CALL_TOOL = "svc:critic:POST:/guard/input"
# cache layer -> the record that stands for one lookup in it (the side that owns the cache writes it)
CACHE_LAYERS = ("llm", "fetch", "kb_search", "verdict")


def as_utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


@dataclass
class RunStats:
    run_id: str
    kind: str = ""
    status: str = ""  # the orchestrator's last word; empty for runs it does not drive (ingestion, recompute)
    steps: int = 0
    cost: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    errors: int = 0
    started_at: datetime | None = None
    updated_at: datetime | None = None
    verdicts: list[str] = field(default_factory=list)
    latencies: dict[str, list[int]] = field(default_factory=dict)  # agent -> latency of each of its steps
    agent_errors: Counter[str] = field(default_factory=Counter)
    cache: dict[str, list[int]] = field(default_factory=dict)  # layer -> [hits, lookups]
    scored: Counter[str] = field(default_factory=Counter)  # dimension -> scores the scorer was asked for
    fallbacks: Counter[str] = field(default_factory=Counter)  # dimension -> local model failed, hosted model asked
    approvals: Counter[str] = field(default_factory=Counter)  # requested, approved, declined
    approval_actions: Counter[str] = field(default_factory=Counter)  # "<action>:<decision>"
    guard_blocks: int = 0  # inputs the critic's input rail refused, from the critic's own records
    guard_seen: bool = False
    guard_blocks_by_caller: int = 0  # the same refusals as the orchestrator saw them
    sanitised: Counter[str] = field(default_factory=Counter)  # rule -> injected passages removed from fetched pages
    # (ts, step_id, latency_ms, the run started waiting for the user here)
    marks: list[tuple[datetime, int, int, bool]] = field(default_factory=list)
    _status_at: tuple[datetime, int] | None = None
    _result_at: tuple[datetime, int] | None = None
    _last: tuple[datetime, int] | None = None
    _last_failed: bool = False

    def absorb(self, record: TraceRecord) -> None:
        moment = as_utc(record.ts) if record.ts is not None else datetime.now(UTC)
        order = (moment, record.step_id)
        self.steps += 1
        self.cost += record.cost_usd
        self.tokens_in += record.tokens_in
        self.tokens_out += record.tokens_out
        self.latencies.setdefault(record.agent, []).append(record.latency_ms)
        if record.error:
            self.errors += 1
            self.agent_errors[record.agent] += 1
        if self._last is None or order >= self._last:
            self._last, self._last_failed = order, bool(record.error)
        self.started_at = moment if self.started_at is None else min(self.started_at, moment)
        self.updated_at = moment if self.updated_at is None else max(self.updated_at, moment)

        tool, given, out = record.tool or "", _dict(record.input), _dict(record.output)
        waiting = False
        if record.agent == ORCHESTRATOR:
            waiting = self._absorb_orchestrator(tool, given, out, order)
        else:
            self._absorb_agent(record, tool, given, out)
        self.marks.append((moment, record.step_id, record.latency_ms, waiting))

    def _absorb_orchestrator(
        self, tool: str, given: dict[str, Any], out: dict[str, Any], order: tuple[datetime, int]
    ) -> bool:
        if tool == "run_start":
            self.kind = str(given.get("kind") or self.kind)
        elif tool == "run_status":
            self.kind = self.kind or str(given.get("kind") or "")
            if self._status_at is None or order >= self._status_at:
                self._status_at, self.status = order, str(out.get("status") or self.status)
            return str(out.get("status")) in WAITING
        elif tool == "result":
            if self._result_at is None or order >= self._result_at:
                self._result_at = order
                self.verdicts = [
                    str(item["verdict"]) for item in out.get("verdicts") or []
                    if isinstance(item, dict) and item.get("verdict")
                ]
        elif tool == "approval_request":
            self.approvals["requested"] += 1
        elif tool == "approval":
            decision = "approved" if out.get("approved") else "declined"
            self.approvals[decision] += 1
            self.approval_actions[f"{out.get('action') or given.get('action') or 'unknown'}:{decision}"] += 1
        elif tool.startswith(VERDICT_CACHE_TOOL) and out.get("status") == 200:
            self._lookup("verdict", bool(_dict(out.get("body")).get("hit")))
        elif tool == GUARD_CALL_TOOL and _dict(out.get("body")).get("allowed") is False:
            self.guard_blocks_by_caller += 1
        return False

    def _absorb_agent(self, record: TraceRecord, tool: str, given: dict[str, Any], out: dict[str, Any]) -> None:
        if record.kind == "llm_call" and tool == "openrouter":
            self._lookup("llm", record.cache_hit)
        elif tool == "fetch":
            self._lookup("fetch", record.cache_hit)
        elif tool == "search_kb":
            self._lookup("kb_search", record.cache_hit)
        elif tool == "score" and out and out.get("why") != "no_evidence":  # with no evidence, no model is asked
            dimension = str(given.get("dimension") or "unknown")
            self.scored[dimension] += 1
            if out.get("fallback"):
                self.fallbacks[dimension] += 1
        elif tool == "guard.input":
            self.guard_seen = True
            if out.get("allowed") is False:
                self.guard_blocks += 1
        elif tool == "sanitiser":
            removed = out.get("removed")
            if isinstance(removed, dict) and removed:
                for rule, count in removed.items():
                    self.sanitised[str(rule)] += int(count) if isinstance(count, int | float) else 1
            else:
                self.sanitised["unknown"] += 1

    def _lookup(self, layer: str, hit: bool) -> None:
        counts = self.cache.setdefault(layer, [0, 0])
        counts[0] += 1 if hit else 0
        counts[1] += 1

    # ------------------------------------------------------------------ derived values

    @property
    def final_status(self) -> str:
        """The orchestrator's status, or for a run it does not drive: did its last step fail."""
        return self.status or ("error" if self._last_failed else "ok")

    @property
    def blocked_inputs(self) -> int:
        """Refused inputs, counted once: from the critic's records, or the caller's if the critic's are absent."""
        return self.guard_blocks if self.guard_seen else self.guard_blocks_by_caller

    @property
    def active_ms(self) -> int:
        """Time the run was working: first step to last, without the gaps spent waiting for the user."""
        marks = sorted(self.marks)
        if not marks:
            return 0
        total = float(marks[0][2])
        for before, after in pairwise(marks):
            if not before[3]:
                total += (after[0] - before[0]).total_seconds() * 1000
        return int(round(total))

    def row(self) -> RunRow:
        return RunRow(
            run_id=self.run_id, cost=round(self.cost, 6), latency=self.active_ms, status=self.final_status,
            steps=self.steps, started_at=self.started_at, updated_at=self.updated_at,
        )


class Ledger:
    """The runs kept in memory, least recently updated first, with a cap on how many."""

    def __init__(self, max_runs: int = 2000) -> None:
        self.max_runs = max_runs
        self.runs: OrderedDict[str, RunStats] = OrderedDict()
        self.version = 0  # changes with every record, so a cached summary knows when it is stale

    def add(self, records: Iterable[TraceRecord]) -> set[str]:
        touched: set[str] = set()
        for record in records:
            stats = self.runs.get(record.run_id)
            if stats is None:
                stats = self.runs[record.run_id] = RunStats(run_id=record.run_id)
            stats.absorb(record)
            self.runs.move_to_end(record.run_id)
            touched.add(record.run_id)
            self.version += 1
        while len(self.runs) > self.max_runs:
            self.runs.popitem(last=False)
        return touched

    def rows(self, run_ids: Iterable[str] | None = None) -> list[RunRow]:
        wanted = self.runs if run_ids is None else [run_id for run_id in run_ids if run_id in self.runs]
        return [self.runs[run_id].row() for run_id in wanted]

    def newest(self) -> list[RunStats]:
        return sorted(
            self.runs.values(), key=lambda stats: (stats.updated_at or datetime.min.replace(tzinfo=UTC), stats.run_id),
            reverse=True,
        )
