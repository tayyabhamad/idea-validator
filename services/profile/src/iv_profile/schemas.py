"""Request and response bodies that only the profile service uses.

Shared formats (`StudentProfile`, `Verdict`, `RunStatus`) come from `ivcommon.schemas`. The models
here cover what that file does not define: credentials, ideas, versions, steps, approvals, turns
and the cache.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, StringConstraints

from ivcommon.schemas import ApprovalPrompt, BudgetState, Model, Question, RunStatus, Verdict

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
RUN_ID_PATTERN = r"^[A-Za-z0-9_.:-]{1,64}$"

Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=EMAIL_PATTERN)]
RunKind = Literal["discover", "validate", "challenge", "whatif"]
RunState = Literal["queued", "running", "waiting_answer", "waiting_approval", "done", "failed"]


# --------------------------------------------------------------------------- users


class Credentials(Model):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class VerifyIn(Model):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class UserOut(Model):
    user_id: str
    email: str


# --------------------------------------------------------------------------- ideas and verdicts


class IdeaCreate(Model):
    user_id: str
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    # When given, the idea is created together with its version 1.
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)] | None = None
    source: Literal["own", "generated"] = "own"
    change_note: str = Field(default="", max_length=500)


class VerdictSummary(Model):
    version: int
    verdict: str
    stability: str
    score: float | None = None
    confidence: float | None = None
    run_id: str = ""


class IdeaOut(Model):
    id: str
    user_id: str
    title: str
    source: str
    created_at: datetime
    latest_version: int = 0  # 0 means the idea has no text yet
    text: str = ""
    latest_verdict: VerdictSummary | None = None


class VersionCreate(Model):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    change_note: str = Field(default="", max_length=500)


class VersionOut(Model):
    idea_id: str
    version: int
    text: str
    change_note: str = ""
    created_at: datetime
    verdict: Verdict | None = None


class VerdictStored(Model):
    id: int
    idea_id: str
    version: int


# --------------------------------------------------------------------------- runs


class RunCreate(RunStatus):
    run_id: str = Field(default="", pattern=r"^$|" + RUN_ID_PATTERN)  # blank: the service makes one
    kind: RunKind  # type: ignore[assignment]
    idea_id: str | None = None


class RunPatch(Model):
    """Any subset of `RunStatus`. Only the fields that are sent are changed."""

    status: RunState | None = None
    state: str | None = Field(default=None, max_length=60)
    questions: list[Question] | None = None
    approval: ApprovalPrompt | None = None
    result: dict[str, Any] | None = None
    spend: BudgetState | None = None
    error: str | None = None
    idea_id: str | None = None


class RunOut(RunStatus):
    idea_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class StepIn(Model):
    input_hash: str = Field(min_length=1, max_length=128)
    output: Any = None


class StepOut(Model):
    run_id: str
    name: str
    input_hash: str
    output: Any = None


class ApprovalIn(Model):
    run_id: str
    action: str = Field(min_length=1, max_length=60)
    decision: Literal["approved", "declined"]
    estimate_cost_usd: float = Field(default=0.0, ge=0)


class ApprovalOut(ApprovalIn):
    id: int
    decided_at: datetime


# --------------------------------------------------------------------------- conversations


class Turn(Model):
    """One clarifying question or answer. Extra keys are kept as sent."""

    model_config = ConfigDict(extra="allow")

    role: str = Field(min_length=1, max_length=20)
    text: str = Field(max_length=4000)
    question_id: str | None = None
    run_id: str | None = None
    ts: datetime | None = None


class ConversationOut(Model):
    idea_id: str
    turns: list[dict[str, Any]] = Field(default_factory=list)


# --------------------------------------------------------------------------- cache


class CacheEntry(Model):
    key: str
    hit: bool
    value: Any = None


class CacheStored(Model):
    key: str
    ttl: int


class VerdictKeyIn(Model):
    idea_text: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    # Left out, each version is filled in: the profile's current one, the rubrics version of this
    # deployment, and the weights and engine versions of `verdict.yaml`.
    profile_version: int | None = None
    rubrics_version: str | None = None
    weights_version: str | None = None
    engine_version: str | None = None


class VerdictKeyOut(Model):
    key: str
