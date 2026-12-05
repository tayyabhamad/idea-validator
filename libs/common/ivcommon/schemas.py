"""Shared data formats (Guide section 2).

Every module validates its inputs and outputs against these models. They are defined once,
here, and copied into each image at build time.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
# How text meant for people names the dimensions. The keys stay in every data field.
DIMENSION_NAMES: dict[str, str] = {
    "demand_pain": "demand and pain",
    "competition": "competition",
    "differentiation": "differentiation",
    "feasibility": "feasibility",
    "risk": "risk",
    "learning": "learning and portfolio value",
}
# The floor applies to the first five dimensions only (Description 5.3).
FLOOR_DIMENSIONS: tuple[str, ...] = DIMENSIONS[:5]

Dimension = Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
Goal = Literal["startup", "portfolio", "course_project"]
VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
Stability = Literal["STABLE", "BORDERLINE"]
ScorerName = Literal["demand_pain", "competition_differentiation", "feasibility_learning", "risk"]


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


# --------------------------------------------------------------------------- profile (M2)


class StudentProfile(Model):
    user_id: str
    skills: list[str] = Field(default_factory=list)
    hours_per_week: float = Field(default=10, ge=0, le=168)
    weeks_available: float = Field(default=12, ge=0, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal = "course_project"
    interests: list[str] = Field(default_factory=list)
    # Bumped on every edit. Part of every cache key, so old verdicts never survive a profile change.
    version: int = 1

    @property
    def total_hours(self) -> float:
        """Hours the whole team can spend: per-person weekly hours x weeks x people."""
        return self.hours_per_week * self.weeks_available * self.team_size


# --------------------------------------------------------------------------- knowledge base (M6)


class CardSource(Model):
    platform: str
    url: str
    fetched_at: datetime | None = None
    external_id: str | None = None


class IdeaCard(Model):
    id: str
    name: str
    summary: str = ""
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list)
    stage: str = "unknown"
    funding_usd: float | None = None
    source: str
    url: str
    published_at: date | None = None
    fetched_at: datetime | None = None
    text: str = ""
    # "product" cards count towards the 1,500 minimum. "complaint" cards are pain evidence.
    kind: Literal["product", "complaint"] = "product"
    sources: list[CardSource] = Field(default_factory=list)
    niche_id: str | None = None
    signals: dict[str, float] = Field(default_factory=dict)


class RawItem(Model):
    """What a scout hands to ingestion. One fetched record, before it becomes a card."""

    source: str
    external_id: str
    url: str
    title: str
    text: str = ""
    tags: list[str] = Field(default_factory=list)
    published_at: date | None = None
    kind: Literal["product", "complaint"] = "product"
    extra: dict[str, Any] = Field(default_factory=dict)


class EvidenceItem(Model):
    evidence_id: str  # "<card_id>#c<chunk index>"
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: datetime | None = None
    card_name: str = ""
    kind: str = "product"
    published_at: date | None = None
    rank_score: float | None = None


class SearchFilters(Model):
    sources: list[str] | None = None
    niches: list[str] | None = None
    kinds: list[str] | None = None
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(Model):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=50)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    run_id: str = ""
    rerank: bool = True


class SearchResponse(Model):
    items: list[EvidenceItem] = Field(default_factory=list)
    cache_hit: bool = False
    n_cards: int = 0
    n_platforms: int = 0


class CardLookupRequest(Model):
    ids: list[str]  # card ids or evidence ids


class CardLookupResponse(Model):
    found: dict[str, EvidenceItem] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)


class IngestionRun(Model):
    run_id: str
    source: str = "all"
    seen: int = 0
    added: int = 0
    merged: int = 0
    dropped: int = 0
    chunks: int = 0


class KBStats(Model):
    cards: int = 0
    product_cards: int = 0
    chunks: int = 0
    by_source: dict[str, int] = Field(default_factory=dict)
    newest_fetched_at: datetime | None = None
    oldest_fetched_at: datetime | None = None
    newest_published_at: date | None = None
    index_version: str = ""


# --------------------------------------------------------------------------- niches (M7)


class Niche(Model):
    id: str
    name: str
    size: int = 0
    trend_slope: float = 0.0
    trend_label: Literal["rising", "flat", "saturated"] = "flat"
    top_terms: list[str] = Field(default_factory=list)
    similarity: float | None = None


class NichePoint(Model):
    month: str  # "YYYY-MM"
    launches: int = 0
    mentions: int = 0


class Gap(Model):
    id: str
    niche_id: str
    niche_name: str = ""
    description: str
    evidence_ids: list[str] = Field(default_factory=list)
    complaint_count: int = 0
    supply_count: int = 0
    score: float = 0.0


# --------------------------------------------------------------------------- scores and verdict (M9 to M11)


class DimensionScore(Model):
    dimension: Dimension
    score: float | None = Field(default=None, ge=0, le=5)
    confidence: float = Field(default=0.0, ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    rubric_version: str = ""
    model: str = ""
    # A scorer abstains instead of scoring when it has no evidence id to cite.
    abstained: bool = False


class DuplicateHit(Model):
    name: str
    url: str = ""
    card_id: str = ""


class VerdictFacts(Model):
    """Computed numbers the gates need. Produced in code by the scorers, never by a model."""

    n_sources: int = 0
    n_platforms: int = 0
    effort_hours: float | None = None
    risk_blockers: list[str] = Field(default_factory=list)
    duplicates: list[DuplicateHit] = Field(default_factory=list)


class ChallengeAdjustment(Model):
    dimension: Dimension
    accepted_objections: int = Field(default=1, ge=0)
    note: str = ""


class VerdictRequest(Model):
    idea_id: str
    version: int = 1
    run_id: str = ""
    profile: StudentProfile
    scores: list[DimensionScore]
    facts: VerdictFacts = Field(default_factory=VerdictFacts)
    adjustments: list[ChallengeAdjustment] = Field(default_factory=list)


class WhatIfChange(Model):
    """One hypothetical edit. Any field left as None is unchanged."""

    dimension: Dimension | None = None
    new_score: float | None = Field(default=None, ge=0, le=5)
    effort_hours: float | None = Field(default=None, ge=0)
    hours_per_week: float | None = Field(default=None, ge=0)
    weeks_available: float | None = Field(default=None, ge=0)
    team_size: int | None = Field(default=None, ge=1)
    note: str = ""


class WhatIfRequest(Model):
    base: VerdictRequest
    change: WhatIfChange


class GoOption(Model):
    change: str
    kind: Literal["score", "hours", "evidence", "risk", "duplicate"] = "score"
    dimension: str | None = None
    from_score: float | None = None
    to_score: float | None = None
    new_score: float | None = None
    new_verdict: str = "GO"
    new_stability: str = "STABLE"


class Flip(Model):
    change: str
    score: float
    verdict: str


class Sensitivity(Model):
    runs: int = 0
    flipped: int = 0
    flips: list[Flip] = Field(default_factory=list)


class Verdict(Model):
    idea_id: str
    version: int = 1
    run_id: str = ""
    verdict: VerdictLabel
    stability: Stability = "STABLE"
    score: float | None = None
    confidence: float | None = None
    gates: dict[str, str] = Field(default_factory=dict)
    gate_details: dict[str, str] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)
    scores: list[DimensionScore] = Field(default_factory=list)
    weakest_dimension: str | None = None
    what_would_make_go: list[GoOption] = Field(default_factory=list)
    sensitivity: Sensitivity = Field(default_factory=Sensitivity)
    versions: dict[str, str] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- tool layer (M5)


class FetchRequest(Model):
    url: str
    # POST is accepted only for API hosts that the allow-list marks as needing it (GraphQL).
    method: Literal["GET", "POST"] = "GET"
    body: Any = None
    run_id: str = ""
    agent: str = "scout"
    use_cache: bool = True
    max_bytes: int = Field(default=800_000, ge=1, le=20_000_000)


class FetchResponse(Model):
    url: str
    status: int
    content_type: str = ""
    text: str = ""
    data: Any = None  # parsed JSON when the response was JSON
    cache_hit: bool = False
    blocked: bool = False
    reason: str = ""
    flags: list[str] = Field(default_factory=list)  # what the sanitiser removed
    fetched_at: datetime | None = None


class ChatMessage(Model):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(Model):
    run_id: str = ""
    agent: str
    tier: Literal["agent", "bulk", "judge"] = "agent"
    messages: list[ChatMessage]
    json_schema: dict[str, Any] | None = None
    schema_name: str = "output"
    temperature: float = 0.2
    max_tokens: int = Field(default=900, ge=1, le=8000)
    parent_step: int | None = None


class LLMResponse(Model):
    content: str = ""
    data: Any = None
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    cache_hit: bool = False
    fallback_used: bool = False


class BudgetState(Model):
    run_id: str
    tokens: int = 0
    pages: int = 0
    steps: int = 0
    cost_usd: float = 0.0
    caps: dict[str, float] = Field(default_factory=dict)
    exceeded: list[str] = Field(default_factory=list)


class BudgetExtend(Model):
    cost_usd: float = 0.0
    pages: int = 0
    tokens: int = 0
    steps: int = 0


# --------------------------------------------------------------------------- ideas and agents (M8, M9, M10, M12)


class IdeaInput(Model):
    idea_id: str
    title: str
    text: str


class GeneratedIdea(Model):
    ref: str  # stable within a Discover run, e.g. "i1"
    title: str
    pitch: str
    target_user: str = ""
    core_features: list[str] = Field(default_factory=list)
    niche_id: str | None = None
    gap_evidence_ids: list[str] = Field(default_factory=list)
    complaints: list[str] = Field(default_factory=list)
    est_hours: float | None = None


class Objection(Model):
    ref: str = ""  # idea ref (Discover) or idea id (Challenge)
    dimension: Dimension
    claim: str
    evidence_ids: list[str] = Field(default_factory=list)


class IdeateRequest(Model):
    run_id: str = ""
    profile: StudentProfile
    niches: list[Niche] = Field(default_factory=list)
    # Niches outside the student's interests, added so the ideas are more varied.
    variety_niche_ids: list[str] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    wish: str = ""
    n: int = Field(default=5, ge=1, le=10)
    round: int = 1
    previous: list[GeneratedIdea] = Field(default_factory=list)
    dropped_reasons: list[str] = Field(default_factory=list)
    parent_step: int | None = None


class IdeasPayload(Model):
    run_id: str = ""
    profile: StudentProfile | None = None
    ideas: list[GeneratedIdea] = Field(default_factory=list)
    parent_step: int | None = None


class SkepticRequest(Model):
    run_id: str = ""
    ideas: list[GeneratedIdea] = Field(default_factory=list)
    # Challenge mode: one validated idea with its scores.
    idea: IdeaInput | None = None
    scores: list[DimensionScore] = Field(default_factory=list)
    focus_dimension: Dimension | None = None
    parent_step: int | None = None


class ObjectionsResponse(Model):
    objections: list[Objection] = Field(default_factory=list)


class ScoreRequest(Model):
    run_id: str = ""
    idea: IdeaInput
    profile: StudentProfile
    parent_step: int | None = None


class ScorerResult(Model):
    scorer: ScorerName
    scores: list[DimensionScore] = Field(default_factory=list)
    facts: VerdictFacts = Field(default_factory=VerdictFacts)
    evidence: list[EvidenceItem] = Field(default_factory=list)


class RubricScoreRequest(Model):
    """Input to the scoring model (M10): rubric, idea, evidence."""

    run_id: str = ""
    dimension: Dimension
    idea_text: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    profile: StudentProfile | None = None
    parent_step: int | None = None


class Claim(Model):
    id: str
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    dimension: str | None = None


class ClaimResult(Model):
    id: str
    supported: bool
    reason: str = ""
    missing_ids: list[str] = Field(default_factory=list)


class CheckRequest(Model):
    run_id: str = ""
    claims: list[Claim]
    parent_step: int | None = None


class CheckResponse(Model):
    results: list[ClaimResult] = Field(default_factory=list)


class InputGuardRequest(Model):
    text: str
    kind: Literal["idea", "niche", "answer"] = "idea"
    run_id: str = ""


class InputGuardResponse(Model):
    allowed: bool = True
    flags: list[str] = Field(default_factory=list)
    cleaned_text: str = ""
    reason: str = ""


class BudgetGuardRequest(Model):
    run_id: str
    spent: BudgetState
    estimate_cost_usd: float = 0.0
    estimate_pages: int = 0
    action: str = "deep_search"


class BudgetGuardResponse(Model):
    decision: Literal["allow", "ask"]
    message: str = ""


# --------------------------------------------------------------------------- runs, events, traces (M3, M13)


class TraceRecord(Model):
    run_id: str
    step_id: int
    parent_step: int | None = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: datetime | None = None


class RunEvent(Model):
    """One line of the live progress stream (Redis Stream `events:<run_id>`)."""

    type: Literal[
        "state", "agent_start", "agent_end", "tool_call", "llm_call", "spend",
        "question", "approval_request", "result", "error", "info",
    ]
    agent: str = ""
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    ts: datetime | None = None


class Question(Model):
    id: str
    text: str
    why: str = ""  # which gate or score the answer changes


class ApprovalPrompt(Model):
    action: str
    message: str
    estimate_cost_usd: float = 0.0
    estimate_pages: int = 0


class RunStart(Model):
    run_id: str
    kind: Literal["discover", "validate", "challenge", "whatif"]
    user_id: str
    payload: dict[str, Any] = Field(default_factory=dict)


class RunStatus(Model):
    run_id: str
    kind: str
    user_id: str = ""
    status: Literal["queued", "running", "waiting_answer", "waiting_approval", "done", "failed"] = "queued"
    state: str = ""
    questions: list[Question] = Field(default_factory=list)
    approval: ApprovalPrompt | None = None
    result: dict[str, Any] | None = None
    spend: BudgetState | None = None
    error: str | None = None
