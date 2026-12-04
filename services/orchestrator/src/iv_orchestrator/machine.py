"""The workflows as explicit state machines. Nothing in this module does I/O.

`next_state` is the whole transition table. The runtime runs one handler per state and then
asks this function where to go, passing a small mapping of facts the handler established.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ivcommon.schemas import BudgetExtend, BudgetState

# Validate
INTAKE = "INTAKE"
EVIDENCE = "EVIDENCE"
SCORE = "SCORE"
VERDICT = "VERDICT"
CHALLENGE = "CHALLENGE"
CARD = "CARD"
# What-if and Challenge start with one extra state, then join the Validate states.
APPLY_CHANGE = "APPLY_CHANGE"
LOAD_VERDICT = "LOAD_VERDICT"
# Discover
REQUEST = "REQUEST"
NICHES = "NICHES"
IDEATE = "IDEATE"
GAP_ANALYSIS = "GAP_ANALYSIS"
SKEPTIC = "SKEPTIC"
CRITIC = "CRITIC"
VALIDATE_SURVIVORS = "VALIDATE_SURVIVORS"
RANK = "RANK"
# Shared
DONE = "DONE"
FAILED = "FAILED"
WAITING_ANSWER = "WAITING_ANSWER"
WAITING_APPROVAL = "WAITING_APPROVAL"

TERMINAL = frozenset({DONE, FAILED})
WAITING = frozenset({WAITING_ANSWER, WAITING_APPROVAL})

VALIDATE_FLOW: dict[str, str] = {
    INTAKE: EVIDENCE, EVIDENCE: SCORE, SCORE: VERDICT, VERDICT: CHALLENGE, CHALLENGE: CARD, CARD: DONE,
}
DISCOVER_FLOW: dict[str, str] = {
    REQUEST: NICHES, NICHES: IDEATE, IDEATE: GAP_ANALYSIS, GAP_ANALYSIS: SKEPTIC, SKEPTIC: CRITIC,
    CRITIC: VALIDATE_SURVIVORS, VALIDATE_SURVIVORS: RANK, RANK: DONE,
}
FLOWS: dict[str, dict[str, str]] = {
    "validate": VALIDATE_FLOW,
    "whatif": {APPLY_CHANGE: INTAKE, **VALIDATE_FLOW},
    "challenge": {LOAD_VERDICT: CHALLENGE, CHALLENGE: CARD, CARD: DONE},
    "discover": DISCOVER_FLOW,
}
INITIAL: dict[str, str] = {
    "validate": INTAKE, "whatif": APPLY_CHANGE, "challenge": LOAD_VERDICT, "discover": REQUEST,
}
# The Validate steps a Discover survivor goes through (steps 2 to 6).
SURVIVOR_STATES: tuple[str, ...] = (EVIDENCE, SCORE, VERDICT, CHALLENGE, CARD)
# States that spend model tokens or pages: the budget is read before each of them.
COSTLY = frozenset({APPLY_CHANGE, SCORE, CHALLENGE, IDEATE, GAP_ANALYSIS, SKEPTIC, CRITIC, VALIDATE_SURVIVORS})

_STATUS: dict[str, str] = {
    DONE: "done", FAILED: "failed", WAITING_ANSWER: "waiting_answer", WAITING_APPROVAL: "waiting_approval",
}


def next_state(kind: str, state: str, context: Mapping[str, Any]) -> str:
    """Where a run goes after `state`.

    `context` holds what the handler found out:
      error      something failed                         -> FAILED
      blocked    the input rail refused the text          -> FAILED
      questions  number of unanswered clarifying questions -> WAITING_ANSWER
      approval   an approval is pending                   -> WAITING_APPROVAL
      resume     the state to go back to after a wait
      cache_hit  INTAKE found a stored verdict            -> CARD
      survivors, enough, round, max_rounds, stopped       (Discover debate loop)
    """
    flow = FLOWS.get(kind)
    if flow is None:
        raise ValueError(f"unknown run kind {kind!r}")
    if state in TERMINAL:
        return state
    if context.get("error"):
        return FAILED
    if state in WAITING:
        still_waiting = context.get("questions") if state == WAITING_ANSWER else context.get("approval")
        if still_waiting:
            return state
        resume = context.get("resume") or INITIAL[kind]
        if resume not in flow:
            raise ValueError(f"cannot resume a {kind} run at {resume!r}")
        return str(resume)
    if state not in flow:
        raise ValueError(f"{state!r} is not a state of a {kind} run")
    if context.get("blocked"):
        return FAILED
    if context.get("questions"):
        return WAITING_ANSWER
    if context.get("approval"):
        return WAITING_APPROVAL
    if state == INTAKE and context.get("cache_hit"):
        return CARD
    if state == CRITIC:
        another_round = (
            not context.get("stopped")
            and int(context.get("survivors", 0)) < int(context.get("enough", 1))
            and int(context.get("round", 1)) < int(context.get("max_rounds", 1))
        )
        return IDEATE if another_round else VALIDATE_SURVIVORS
    return flow[state]


def status_for(state: str) -> str:
    """The `RunStatus.status` value that goes with a state."""
    return _STATUS.get(state, "running")


def over_budget(spent: BudgetState, estimate: BudgetExtend | None = None) -> list[str]:
    """Counters that have reached their cap, or would pass it once `estimate` is added.

    A counter with no cap is unlimited. With no estimate, a counter exactly at its cap counts:
    the next call on it would be refused.
    """
    used = {"tokens": spent.tokens, "pages": spent.pages, "steps": spent.steps, "cost_usd": spent.cost_usd}
    extra = estimate.model_dump() if estimate is not None else {}
    over = set(spent.exceeded)
    for name, cap in spent.caps.items():
        if name not in used or cap <= 0:
            continue
        add = float(extra.get(name, 0) or 0)
        if (add > 0 and used[name] + add > cap + 1e-9) or (add <= 0 and used[name] >= cap - 1e-9):
            over.add(name)
    return sorted(over)
