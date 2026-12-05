"""What one run carries between states, and the two ways a handler can pause a run."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ivcommon.schemas import (
    ApprovalPrompt,
    BudgetExtend,
    DimensionScore,
    EvidenceItem,
    Gap,
    GeneratedIdea,
    IdeaInput,
    Niche,
    Question,
    RunStart,
    RunStatus,
    StudentProfile,
    Verdict,
    VerdictFacts,
    VerdictRequest,
)

BUDGET_KEY = "budget"


def safe_name(value: str, limit: int = 40) -> str:
    """Make a value usable inside a step name (one URL path segment)."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", value)[:limit] or "x"


class NeedsAnswer(Exception):
    """INTAKE has clarifying questions: the run waits for the user's answers."""

    def __init__(self, questions: list[Question]) -> None:
        super().__init__("clarifying questions")
        self.questions = questions


class NeedsApproval(Exception):
    """A costly step needs the user's yes or no before it runs."""

    def __init__(self, key: str, prompt: ApprovalPrompt, extend: BudgetExtend | None = None) -> None:
        super().__init__(prompt.message)
        self.key = key
        self.prompt = prompt
        self.extend = extend


class InvalidOutput(RuntimeError):
    """An agent answered, but not with data the shared schema accepts."""


@dataclass
class Pending:
    """An approval the run is waiting for. `extend` is added to the budget if the user approves."""

    key: str
    prompt: ApprovalPrompt
    extend: BudgetExtend | None = None


@dataclass(frozen=True)
class StateHandler:
    """One state of a workflow.

    `inputs` names everything the result depends on; its hash decides whether a stored result
    can be reused. `run` does the work and returns a JSON-ready result. `apply` copies a result,
    fresh or reused, into the context. The first argument of `inputs` and `run` is the runtime.
    """

    inputs: Callable[[Any, RunContext], dict[str, Any]]
    run: Callable[[Any, RunContext], Awaitable[dict[str, Any]]]
    apply: Callable[[RunContext, dict[str, Any]], None]
    name: Callable[[RunContext], str] | None = None  # step name when it is not just the state name
    prefixed: bool = True  # False: the step name is the same for a run and for a Discover survivor


@dataclass
class RunContext:
    start: RunStart
    status: RunStatus
    state: str
    enough: int = 1
    max_rounds: int = 1
    resume_state: str = ""
    prepared: bool = False
    reloaded: bool = False  # rebuilt from the stored pause, in a process that did not start the run
    parent: RunContext | None = None
    prefix: str = ""  # step-name prefix: "" for the run itself, "idea.<ref>." for a Discover survivor
    # inputs
    profile: StudentProfile | None = None
    profile_found: bool = True
    idea: IdeaInput | None = None
    base_text: str = ""  # the idea text before clarifying answers were appended
    version: int = 1
    base_run_id: str = ""  # an earlier run whose stored steps may be reused (what-if)
    salt: str = ""  # changes every input hash, which forces every step to run again
    skip_questions: bool = False
    use_cache: bool = True
    effort_cap: float | None = None  # what-if: the user cut the scope to fit this many hours of work
    focus_dimension: str | None = None
    challenged_claim: str = ""
    # waits
    questions: list[Question] = field(default_factory=list)
    asked: dict[str, str] = field(default_factory=dict)  # question id -> question text
    answers: dict[str, str] = field(default_factory=dict)
    decisions: dict[str, bool] = field(default_factory=dict)  # approval key -> approved
    pending: Pending | None = None
    budget_declined: bool = False
    todo: list[dict[str, Any]] = field(default_factory=list)  # side effects of an answer or a decision
    # what the Validate states produce
    blocked: str = ""
    cache_key: str = ""
    cache_hit: bool = False
    cacheable: bool = True
    evidence: list[EvidenceItem] = field(default_factory=list)
    deep_search: str = ""
    scores: list[DimensionScore] = field(default_factory=list)
    facts: VerdictFacts = field(default_factory=VerdictFacts)
    failed_scorers: list[str] = field(default_factory=list)
    request: VerdictRequest | None = None
    verdict: Verdict | None = None
    challenge: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    reused: list[str] = field(default_factory=list)
    # what the Discover states produce
    wish: str = ""
    explore: bool = True
    niches: list[Niche] = field(default_factory=list)
    variety_niche_ids: list[str] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    rounds_done: int = 0
    round_ideas: list[GeneratedIdea] = field(default_factory=list)
    round_objections: list[dict[str, Any]] = field(default_factory=list)
    survivors: list[GeneratedIdea] = field(default_factory=list)
    dropped: list[dict[str, Any]] = field(default_factory=list)
    validated: list[dict[str, Any]] = field(default_factory=list)

    # ------------------------------------------------------------------ identity
    @property
    def run_id(self) -> str:
        return self.start.run_id

    @property
    def kind(self) -> str:
        return self.start.kind

    @property
    def user_id(self) -> str:
        return self.start.user_id

    @property
    def root(self) -> RunContext:
        return self if self.parent is None else self.parent.root

    def need_profile(self) -> StudentProfile:
        if self.profile is None:
            raise RuntimeError("the profile was not loaded")
        return self.profile

    def need_idea(self) -> IdeaInput:
        if self.idea is None:
            raise RuntimeError("the run has no idea yet")
        return self.idea

    def need_verdict(self) -> Verdict:
        if self.verdict is None:
            raise RuntimeError("the run has no verdict yet")
        return self.verdict

    def approval_key(self, action: str) -> str:
        """One decision per action and idea, so a Discover run can ask about each thin idea."""
        return f"{action}:{self.idea.idea_id}" if self.idea is not None else action

    def child(self, ref: str) -> RunContext:
        """The context of one Discover survivor: same run, same decisions, its own Validate data."""
        root = self.root
        return RunContext(
            start=self.start, status=self.status, state=self.state, parent=self, prepared=True,
            prefix=f"idea.{safe_name(ref, 24)}.", profile=self.profile, profile_found=self.profile_found,
            decisions=root.decisions, skip_questions=True, use_cache=False, salt=self.salt,
        )

    # ------------------------------------------------------------------ for next_state
    def signals(self) -> dict[str, Any]:
        return {
            "blocked": bool(self.blocked),
            "questions": len(self.questions),
            "approval": self.pending is not None,
            "resume": self.resume_state,
            "cache_hit": self.cache_hit,
            "survivors": len(self.survivors),
            "enough": self.enough,
            "round": self.rounds_done,
            "max_rounds": self.max_rounds,
            "stopped": self.budget_declined,
        }

    # ------------------------------------------------------------------ persisted pause
    def snapshot(self) -> dict[str, Any]:
        """What is needed to continue this run in another process after a wait."""
        pending = self.pending
        return {
            "start": self.start.model_dump(mode="json"),
            "resume_state": self.resume_state,
            "asked": self.asked,
            "answers": self.answers,
            "decisions": self.decisions,
            "budget_declined": self.budget_declined,
            "pending": None if pending is None else {
                "key": pending.key,
                "prompt": pending.prompt.model_dump(mode="json"),
                "extend": None if pending.extend is None else pending.extend.model_dump(mode="json"),
            },
        }

    def restore(self, snapshot: dict[str, Any]) -> None:
        self.resume_state = str(snapshot.get("resume_state") or "")
        self.asked = dict(snapshot.get("asked") or {})
        self.answers = dict(snapshot.get("answers") or {})
        self.decisions.update(snapshot.get("decisions") or {})
        self.budget_declined = bool(snapshot.get("budget_declined"))
        pending = snapshot.get("pending")
        if pending:
            self.pending = Pending(
                key=pending["key"],
                prompt=ApprovalPrompt.model_validate(pending["prompt"]),
                extend=BudgetExtend.model_validate(pending["extend"]) if pending.get("extend") else None,
            )
