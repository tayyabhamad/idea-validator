"""Handlers for the Validate states, and for the first state of a what-if and of a challenge run.

A handler never decides a verdict: scores come from the validators (M9), the verdict from the
Verdict Engine (M11), and an objection changes a score only through M11's adjustment rule.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from pydantic import ValidationError

from ivcommon.clients import LLMOutputError, ReplayMiss, ServiceError
from ivcommon.schemas import (
    DIMENSIONS,
    ApprovalPrompt,
    BudgetGuardRequest,
    BudgetGuardResponse,
    CardLookupRequest,
    CardLookupResponse,
    ChallengeAdjustment,
    CheckRequest,
    CheckResponse,
    Claim,
    DimensionScore,
    EvidenceItem,
    IdeaInput,
    InputGuardRequest,
    InputGuardResponse,
    Objection,
    ObjectionsResponse,
    Question,
    ScoreRequest,
    ScorerResult,
    SearchRequest,
    SearchResponse,
    SkepticRequest,
    StudentProfile,
    Verdict,
    VerdictFacts,
    VerdictRequest,
    WhatIfChange,
)
from ivcommon.settings import settings

from .config import ConfigError
from .context import InvalidOutput, NeedsAnswer, NeedsApproval, RunContext, StateHandler, safe_name
from .intake import Need, question_needs
from .machine import APPLY_CHANGE, CARD, CHALLENGE, EVIDENCE, INTAKE, LOAD_VERDICT, SCORE, VERDICT
from .models import CacheEntry, QuestionsOut, RewriteOut, StepRecord
from .services import BudgetExceeded

if TYPE_CHECKING:
    from .runtime import Runtime

# The four scorers (M9) and the dimensions each one returns.
SCORERS: dict[str, tuple[str, ...]] = {
    "demand_pain": ("demand_pain",),
    "competition_differentiation": ("competition", "differentiation"),
    "feasibility_learning": ("feasibility", "learning"),
    "risk": ("risk",),
}
# Which scorer fills which fact (architecture, section 3, validators).
FACT_OWNER: dict[str, str] = {
    "n_sources": "demand_pain",
    "n_platforms": "demand_pain",
    "duplicates": "competition_differentiation",
    "effort_hours": "feasibility_learning",
    "risk_blockers": "risk",
}
TIME_FIELDS: tuple[str, ...] = ("hours_per_week", "weeks_available", "team_size")
# Only this scorer reads the time budget, so a change of hours re-runs it and reuses the other three.
TIME_SCORER = "feasibility_learning"
SEARCH_TOP_K = 12
INVALID_OUTPUT_ATTEMPTS = 2  # an answer the schema rejects is asked for once more, like `llm_json` does
VERDICT_CACHE_TTL_S = int(os.getenv("VERDICT_CACHE_TTL_S", "86400"))
DEEP_SEARCH_SOURCES = [s for s in os.getenv("DEEP_SEARCH_SOURCES", "hn,github,yc").split(",") if s]
_PER_WEEK = re.compile(r"(\d+(?:\.\d+)?)\s*h per person per week")
_FITS_IN = re.compile(r"to what fits in (\d+(?:\.\d+)?)\s*h")


# --------------------------------------------------------------------------- pure helpers


def idea_view(idea: IdeaInput) -> dict[str, str]:
    return {"title": idea.title, "text": idea.text}


def profile_view(profile: StudentProfile, *, time: bool = True) -> dict[str, Any]:
    """The profile fields a step depends on. The version is left out: the fields themselves are hashed."""
    data = profile.model_dump(mode="json", exclude={"user_id", "version"})
    if not time:
        for name in TIME_FIELDS:
            data.pop(name, None)
    return data


def abstained(dimension: str, reason: str) -> DimensionScore:
    return DimensionScore(dimension=dimension, score=None, confidence=0.0, abstained=True, reason=reason)  # type: ignore[arg-type]


def abstained_result(scorer: str, reason: str) -> ScorerResult:
    return ScorerResult(scorer=scorer, scores=[abstained(d, reason) for d in SCORERS[scorer]])  # type: ignore[arg-type]


def check_scorer_result(scorer: str, raw: Any) -> ScorerResult:
    """Validate a scorer's answer and keep exactly the dimensions that scorer owns."""
    result = ScorerResult.model_validate(raw)
    if result.scorer != scorer:
        raise ValueError(f"asked {scorer}, the answer is from {result.scorer}")
    by_dimension: dict[str, DimensionScore] = {score.dimension: score for score in result.scores}
    scores: list[DimensionScore] = []
    for dimension in SCORERS[scorer]:
        score = by_dimension.get(dimension)
        if score is None:
            scores.append(abstained(dimension, "the scorer returned no score for this dimension"))
        elif score.score is None and not score.abstained:
            scores.append(score.model_copy(update={"abstained": True}))
        else:
            scores.append(score)
    return result.model_copy(update={"scores": scores})


def merge_results(results: list[ScorerResult]) -> tuple[list[DimensionScore], VerdictFacts, list[EvidenceItem]]:
    """Four scorer results become six scores (in the fixed order), one set of facts and the evidence they cite."""
    by_dimension: dict[str, DimensionScore] = {}
    facts: dict[str, Any] = {}
    evidence: dict[str, EvidenceItem] = {}
    for result in results:
        for score in result.scores:
            by_dimension[score.dimension] = score
        for fact, owner in FACT_OWNER.items():
            if owner == result.scorer:
                facts[fact] = getattr(result.facts, fact)
        for item in result.evidence:
            evidence.setdefault(item.evidence_id, item)
    scores = [by_dimension.get(d) or abstained(d, "no scorer returned this dimension") for d in DIMENSIONS]
    return scores, VerdictFacts(**facts), list(evidence.values())


def merge_evidence(*groups: list[EvidenceItem]) -> list[EvidenceItem]:
    merged: dict[str, EvidenceItem] = {}
    for group in groups:
        for item in group:
            merged.setdefault(item.evidence_id, item)
    return list(merged.values())


def to_adjustments(accepted: list[dict[str, Any]]) -> list[ChallengeAdjustment]:
    """One adjustment per dimension, counting the objections the critic accepted against it."""
    grouped: dict[str, list[str]] = {}
    for entry in accepted:
        grouped.setdefault(entry["dimension"], []).append(entry["claim"])
    return [
        ChallengeAdjustment(dimension=dimension, accepted_objections=len(claims), note="; ".join(claims)[:400])  # type: ignore[arg-type]
        for dimension, claims in grouped.items()
    ]


def merge_adjustments(old: list[ChallengeAdjustment], new: list[ChallengeAdjustment]) -> list[ChallengeAdjustment]:
    merged: dict[str, ChallengeAdjustment] = {}
    for adjustment in [*old, *new]:
        known = merged.get(adjustment.dimension)
        merged[adjustment.dimension] = adjustment if known is None else known.model_copy(update={
            "accepted_objections": known.accepted_objections + adjustment.accepted_objections,
            "note": "; ".join(part for part in (known.note, adjustment.note) if part)[:400],
        })
    return list(merged.values())


def challenged_claims(
    before: Verdict, accepted: list[dict[str, Any]], discarded: list[dict[str, Any]], focus: str | None, claim: str = ""
) -> list[dict[str, Any]]:
    """What happened to each challenged claim. `supported` means the claim was defended."""
    dimensions = [focus] if focus else sorted({entry["dimension"] for entry in [*accepted, *discarded]})
    claims: list[dict[str, Any]] = []
    for dimension in dimensions:
        score = next((s for s in before.scores if s.dimension == dimension), None)
        against = [entry for entry in accepted if entry["dimension"] == dimension]
        rejected = [entry for entry in discarded if entry["dimension"] == dimension]
        if against:
            reason = "Removed. Objection backed by evidence: " + "; ".join(entry["claim"] for entry in against)
        elif rejected:
            reason = f"Defended. {len(rejected)} objection(s) were raised and none was backed by its evidence."
        else:
            reason = "Defended. The Skeptic raised no objection."
        claims.append({
            "id": dimension,
            "text": (claim if dimension == focus and claim else (score.reason if score is not None else "")),
            "evidence_ids": score.evidence_ids if score is not None else [],
            "dimension": dimension,
            "supported": not against,
            "reason": reason[:500],
            "missing_ids": [],
        })
    return claims


@dataclass(frozen=True)
class Change:
    mode: str  # "text": rewrite the idea, "hours": change the time budget for this run, "evidence": look again
    description: str
    profile_updates: dict[str, float]
    # A scope cut: the user narrows the idea to fit this many hours of work. The effort estimate moves in
    # whole components (tens of hours), so the narrowed text alone may not show the cut; the verdict is
    # decided on at most these hours, which is what the option's own prediction assumed.
    effort_cap: float | None = None


def resolve_change(payload: dict[str, Any], verdict: Verdict) -> Change:
    """Turn a what-if request into what has to change: the idea text, or a profile figure for this run."""
    index = payload.get("option_index")
    if index is not None:
        options = verdict.what_would_make_go
        if not 0 <= int(index) < len(options):
            raise ValueError(f"option_index {index} is out of range: the verdict offers {len(options)} option(s)")
        option = options[int(index)]
        if option.kind == "hours":
            per_week = _PER_WEEK.search(option.change)
            if per_week:
                return Change("hours", option.change, {"hours_per_week": min(168.0, float(per_week.group(1)))})
            fits = _FITS_IN.search(option.change)  # "cut scope" changes the idea itself
            return Change("text", option.change, {}, float(fits.group(1)) if fits else None)
        if option.kind == "evidence":
            return Change("evidence", option.change, {})
        return Change("text", option.change, {})
    raw = payload.get("change") if isinstance(payload.get("change"), dict) else payload
    change = WhatIfChange.model_validate(raw)
    updates = {name: float(getattr(change, name)) for name in TIME_FIELDS if getattr(change, name) is not None}
    if updates:
        stated = ", ".join(f"{name} = {value:g}" for name, value in updates.items())
        return Change("hours", change.note or f"Change the time budget: {stated}", updates)
    if change.dimension is not None and change.new_score is not None:
        return Change("text", change.note or f"Raise {change.dimension} to {change.new_score:g}", {})
    if change.effort_hours is not None:
        return Change(
            "text", change.note or f"Cut the scope to about {change.effort_hours:g} hours of work", {},
            float(change.effort_hours),
        )
    raise ValueError("the what-if request names no change")


# --------------------------------------------------------------------------- shared calls


async def verdict_cache_key(rt: Runtime, ctx: RunContext, text: str) -> str:
    """Ask the profile service for the versioned cache key. No key means this run does not use the cache."""
    try:
        raw = await rt.call(ctx, "profile", "POST", "/cache/verdict-key", {
            "idea_text": text, "user_id": ctx.user_id, "profile_version": ctx.need_profile().version,
            "rubrics_version": settings.rubrics_version,
        })
        return str(raw["key"])
    except (ServiceError, KeyError, TypeError) as exc:
        await rt.event(ctx, "info", message=f"verdict cache not used: {exc}")
        return ""


def cache_path(key: str) -> str:
    return "/cache/" + quote(key, safe="/:@")


async def latest_verdict(rt: Runtime, ctx: RunContext, idea_id: str) -> Verdict:
    raw = await rt.call(ctx, "profile", "GET", "/verdicts", params={"idea_id": idea_id})
    items = raw.get("items", []) if isinstance(raw, dict) else (raw or [])
    verdicts = [Verdict.model_validate(item) for item in items]
    if not verdicts:
        raise ValueError("this idea has no verdict yet: validate it first")
    newest = max(verdict.version for verdict in verdicts)
    return [verdict for verdict in verdicts if verdict.version == newest][-1]  # stored oldest first


async def check_objections(
    rt: Runtime, ctx: RunContext, objections: list[Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Send the objections to the Critic. Returns (accepted, discarded): only an objection the
    Critic finds supported by its evidence is accepted, and one with no evidence id never is."""
    numbered = [(f"o{n}", objection) for n, objection in enumerate(objections, start=1)]
    claims = [
        Claim(id=cid, text=o.claim, evidence_ids=o.evidence_ids, dimension=o.dimension)
        for cid, o in numbered if o.evidence_ids
    ]
    results = {}
    if claims:
        request = CheckRequest(run_id=ctx.run_id, claims=claims, parent_step=rt.current_step())
        response = CheckResponse.model_validate(await rt.call(ctx, "critic", "POST", "/check", request))
        results = {result.id: result for result in response.results}
    accepted: list[dict[str, Any]] = []
    discarded: list[dict[str, Any]] = []
    for cid, objection in numbered:
        result = results.get(cid)
        entry = {"id": cid, **objection.model_dump(mode="json")}
        if result is not None and result.supported:
            accepted.append({**entry, "reason": result.reason})
        else:
            why = result.reason if result is not None else (
                "the Critic did not check it" if objection.evidence_ids else "it cites no evidence id"
            )
            discarded.append({**entry, "reason": why or "its evidence does not support it"})
    return accepted, discarded


# --------------------------------------------------------------------------- INTAKE


def intake_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    profile = ctx.need_profile()
    return {
        "idea": idea_view(ctx.need_idea()), "user_id": ctx.user_id, "profile_version": profile.version,
        "hours": [profile.hours_per_week, profile.weeks_available], "profile_found": ctx.profile_found,
        "answered": sorted(ctx.answers), "ask": not ctx.skip_questions, "use_cache": ctx.use_cache,
    }


async def word_questions(rt: Runtime, ctx: RunContext, idea: IdeaInput, needs: list[Need]) -> list[Question]:
    """One model call words the questions. Which questions, and why, was decided in code."""
    wording: dict[str, str] = {}
    try:
        out = await rt.llm(
            ctx, "questions", QuestionsOut, idea_title=idea.title, idea_text=idea.text,
            needs=json.dumps([{"id": need.id, "why": need.why} for need in needs], indent=2),
        )
        wording = {question.id: question.text.strip() for question in out.questions}
    except (ServiceError, LLMOutputError, ReplayMiss, ConfigError, ValidationError) as exc:
        await rt.event(ctx, "info", message=f"question wording failed, the default wording is used: {exc}")
    return [Question(id=need.id, text=wording.get(need.id) or need.default_text, why=need.why) for need in needs]


async def intake_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    idea = ctx.need_idea()
    request = InputGuardRequest(text=idea.text, kind="idea", run_id=ctx.run_id)
    guard = InputGuardResponse.model_validate(await rt.call(ctx, "critic", "POST", "/guard/input", request))
    if not guard.allowed:
        return {"blocked": guard.reason or "the input rail refused this text", "flags": guard.flags}
    text = guard.cleaned_text.strip() or idea.text
    out: dict[str, Any] = {"text": text, "flags": guard.flags, "cache_key": "", "cached": None}
    if ctx.use_cache:
        key = await verdict_cache_key(rt, ctx, text)
        out["cache_key"] = key
        if key:
            entry = CacheEntry.model_validate(await rt.call(ctx, "profile", "GET", cache_path(key), allow_404=True) or {})
            if entry.hit and isinstance(entry.value, dict) and "verdict" in entry.value:
                out["cached"] = entry.value
                await rt.event(
                    ctx, "info", agent=INTAKE, data={"cache_hit": True},
                    message="Cache hit: this idea, profile and rule set already have a verdict, so it is returned as is.",
                )
                return out
    if not ctx.answers and not ctx.skip_questions:
        needs = question_needs(text, ctx.need_profile(), ctx.profile_found)
        if needs:
            raise NeedsAnswer(await word_questions(rt, ctx, idea.model_copy(update={"text": text}), needs))
    return out


def intake_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    if out.get("blocked"):
        ctx.blocked = str(out["blocked"])
        return
    idea = ctx.need_idea().model_copy(update={"text": out["text"]})
    ctx.idea = idea
    ctx.cache_key = str(out.get("cache_key") or "")
    cached = out.get("cached")
    if cached:
        stamp = {"idea_id": idea.idea_id, "version": ctx.version, "run_id": ctx.run_id}
        ctx.cache_hit = True
        ctx.verdict = Verdict.model_validate(cached["verdict"]).model_copy(update=stamp)
        if cached.get("request"):
            ctx.request = VerdictRequest.model_validate(cached["request"]).model_copy(update=stamp)
        ctx.evidence = [EvidenceItem.model_validate(item) for item in cached.get("evidence") or []]


# --------------------------------------------------------------------------- EVIDENCE


def evidence_query(idea: IdeaInput) -> str:
    return f"{idea.title}. {idea.text}"[:2000]


def evidence_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {
        "query": evidence_query(ctx.need_idea()),
        "min_items": rt.budgets.deep_search.min_evidence_items,
        "decision": ctx.decisions.get(ctx.approval_key("deep_search")),
        "budget_declined": ctx.root.budget_declined,
    }


async def _search(rt: Runtime, ctx: RunContext, query: str) -> SearchResponse:
    request = SearchRequest(query=query, top_k=SEARCH_TOP_K, run_id=ctx.run_id)
    return SearchResponse.model_validate(await rt.call(ctx, "kb", "POST", "/search", request))


async def evidence_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    idea = ctx.need_idea()
    deep = rt.budgets.deep_search
    query = evidence_query(idea)
    found = await _search(rt, ctx, query)

    def result(note: str) -> dict[str, Any]:
        return {
            "items": [item.model_dump(mode="json") for item in found.items],
            "n_cards": found.n_cards, "n_platforms": found.n_platforms, "deep_search": note,
        }

    if len(found.items) >= deep.min_evidence_items:
        return result("not needed")
    if ctx.root.budget_declined:
        return result("skipped: the budget extension was declined")
    key = ctx.approval_key("deep_search")
    decision = ctx.decisions.get(key)
    if decision is None:
        guard_request = BudgetGuardRequest(
            run_id=ctx.run_id, spent=await rt.budget(ctx), estimate_cost_usd=deep.estimate_cost_usd,
            estimate_pages=deep.pages, action="deep_search",
        )
        try:
            raw = await rt.call(ctx, "critic", "POST", "/guard/budget", guard_request)
            ask = BudgetGuardResponse.model_validate(raw).decision == "ask"
        except (ServiceError, ValidationError):
            ask = True  # no answer from the budget guard: asking the user is the safe side
        if ask:
            prompt = ApprovalPrompt(
                action="deep_search",
                message=(
                    f'Only {len(found.items)} evidence item(s) were found for "{idea.title}"; a confident verdict '
                    f"needs at least {deep.min_evidence_items}. A deep search would fetch up to {deep.pages} pages "
                    f"and cost about ${deep.estimate_cost_usd:.2f}. Approve it, or decline to continue with the "
                    "evidence there is."
                ),
                estimate_cost_usd=deep.estimate_cost_usd,
                estimate_pages=deep.pages,
            )
            raise NeedsApproval(key, prompt, deep.extend)
        decision = True  # the guard allows it within the current budget
    if not decision:
        return result("declined")
    try:
        scouted = await rt.call(ctx, "scouts", "POST", "/scout", {
            "query": f"{idea.title} {idea.text}"[:300], "sources": DEEP_SEARCH_SOURCES,
            "max_pages": deep.pages, "run_id": ctx.run_id,
        })
        if int((scouted or {}).get("items") or 0) > 0:
            # New raw items become searchable cards only after an ingestion run (repeatable by contract).
            await rt.call(ctx, "kb", "POST", "/ingest/run", {})
        found = await _search(rt, ctx, query)
    except ServiceError as exc:
        await rt.event(ctx, "info", message=f"deep search failed, continuing with the evidence there is: {exc}")
        return result(f"failed: {exc}"[:200])
    return result("ran")


def evidence_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.evidence = [EvidenceItem.model_validate(item) for item in out.get("items") or []]
    ctx.deep_search = str(out.get("deep_search") or "")
    if ctx.deep_search not in ("not needed", "ran"):
        # Declined, skipped or failed: the verdict rests on less evidence than a search would have found.
        # Served from the cache, it would keep the same idea from ever being offered the search again.
        ctx.cacheable = False


# --------------------------------------------------------------------------- SCORE


def score_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {
        "idea": idea_view(ctx.need_idea()), "profile": profile_view(ctx.need_profile()),
        "budget_declined": ctx.root.budget_declined,
    }


async def _run_scorer(rt: Runtime, ctx: RunContext, scorer: str) -> tuple[ScorerResult, str]:
    """One scorer, as its own stored step. Returns the result and, if it failed, why."""
    idea, profile = ctx.need_idea(), ctx.need_profile()
    if ctx.root.budget_declined:
        reason = "not scored: the budget extension was declined"
        return abstained_result(scorer, reason), reason
    inputs = {"idea": idea_view(idea), "profile": profile_view(profile, time=scorer == TIME_SCORER)}

    async def ask() -> dict[str, Any]:
        problem = ""
        for _ in range(INVALID_OUTPUT_ATTEMPTS):
            request = ScoreRequest(run_id=ctx.run_id, idea=idea, profile=profile, parent_step=rt.current_step())
            raw = await rt.call(ctx, "validators", "POST", f"/score/{scorer}", request)
            try:
                return check_scorer_result(scorer, raw).model_dump(mode="json")
            except (ValidationError, ValueError) as exc:
                problem = str(exc)[:300]
        raise InvalidOutput(f"invalid data from the scorer: {problem}")

    try:
        return ScorerResult.model_validate(await rt.step(ctx, f"{SCORE}.{scorer}", inputs, ask)), ""
    except (ServiceError, InvalidOutput) as exc:
        reason = f"scorer {scorer} failed: {exc}"[:300]
        await rt.event(ctx, "info", agent=f"{ctx.prefix}{SCORE}.{scorer}", message=reason)
        return abstained_result(scorer, reason), reason


async def score_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    """The four scorers in parallel. One that fails after its retries abstains; the others still count."""
    outcomes = await asyncio.gather(*(_run_scorer(rt, ctx, scorer) for scorer in SCORERS), return_exceptions=True)
    errors = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
    if errors:  # a budget stop or a bug: the scorers that finished are stored and will be reused
        raise next((e for e in errors if isinstance(e, BudgetExceeded)), errors[0])
    pairs = [outcome for outcome in outcomes if not isinstance(outcome, BaseException)]
    scores, facts, evidence = merge_results([result for result, _ in pairs])
    failed = {scorer: reason for scorer, (_, reason) in zip(SCORERS, pairs, strict=True) if reason}
    return {
        "scores": [score.model_dump(mode="json") for score in scores],
        "facts": facts.model_dump(mode="json"),
        "evidence": [item.model_dump(mode="json") for item in evidence],
        "failed": failed,
        "complete": not failed,  # an incomplete result is never reused: the failed scorer is tried again
    }


def score_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.scores = [DimensionScore.model_validate(score) for score in out["scores"]]
    ctx.facts = VerdictFacts.model_validate(out["facts"])
    cap, effort = ctx.effort_cap, ctx.facts.effort_hours
    if cap is not None and effort is not None and effort > cap:
        ctx.facts = ctx.facts.model_copy(update={"effort_hours": cap})  # the scope the user cut to (what-if)
    ctx.evidence = merge_evidence(ctx.evidence, [EvidenceItem.model_validate(item) for item in out["evidence"]])
    ctx.failed_scorers = sorted(out.get("failed") or {})
    if ctx.failed_scorers:
        ctx.cacheable = False  # a verdict weakened by a failure must not be served from the cache later


# --------------------------------------------------------------------------- VERDICT


def verdict_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {
        "idea_id": ctx.need_idea().idea_id, "version": ctx.version, "profile": profile_view(ctx.need_profile()),
        "scores": [score.model_dump(mode="json") for score in ctx.scores], "facts": ctx.facts.model_dump(mode="json"),
    }


async def verdict_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    request = VerdictRequest(
        idea_id=ctx.need_idea().idea_id, version=ctx.version, run_id=ctx.run_id,
        profile=ctx.need_profile(), scores=ctx.scores, facts=ctx.facts,
    )
    verdict = Verdict.model_validate(await rt.call(ctx, "verdict", "POST", "/verdict", request))
    return {"request": request.model_dump(mode="json"), "verdict": verdict.model_dump(mode="json")}


def verdict_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.request = VerdictRequest.model_validate(out["request"]).model_copy(update={"run_id": ctx.run_id})
    ctx.verdict = Verdict.model_validate(out["verdict"]).model_copy(update={"run_id": ctx.run_id})


# --------------------------------------------------------------------------- CHALLENGE


def debate_inputs(ctx: RunContext) -> dict[str, Any]:
    """What the objections depend on: the idea and its scores, not the hours or the gates."""
    return {
        "idea": idea_view(ctx.need_idea()),
        "scores": [[s.dimension, s.score, s.confidence, s.abstained] for s in ctx.need_verdict().scores],
        "focus": ctx.focus_dimension,
    }


def challenge_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    # The result holds the recomputed verdict, so everything the verdict depends on is an input.
    request = ctx.request.model_dump(mode="json", exclude={"run_id"}) if ctx.request is not None else None
    return {
        **debate_inputs(ctx), "request": request, "claim": ctx.challenged_claim,
        "budget_declined": ctx.root.budget_declined,
    }


async def challenge_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    """The Skeptic objects, the Critic keeps the objections its evidence supports, M11 recomputes."""
    verdict, request, focus = ctx.need_verdict(), ctx.request, ctx.focus_dimension
    out: dict[str, Any] = {
        "skipped": "", "accepted": [], "discarded": [], "adjustments": [], "claims": [],
        "verdict": verdict.model_dump(mode="json"),
        "request": request.model_dump(mode="json") if request is not None else None,
    }
    required = ctx.kind == "challenge"  # the user asked for exactly this, so a failure fails the run
    if request is None or ctx.root.budget_declined:
        out["skipped"] = "the budget extension was declined" if request is not None else "the verdict's inputs are not stored"
        if required:
            raise RuntimeError(f"the challenge cannot run: {out['skipped']}")
        return out

    async def debate() -> dict[str, Any]:
        skeptic = SkepticRequest(
            run_id=ctx.run_id, idea=ctx.need_idea(), scores=verdict.scores,
            focus_dimension=focus, parent_step=rt.current_step(),  # type: ignore[arg-type]
        )
        raw = await rt.call(ctx, "ideation", "POST", "/skeptic", skeptic)
        objections: list[Objection] = ObjectionsResponse.model_validate(raw).objections
        if focus:
            objections = [objection for objection in objections if objection.dimension == focus]
        kept, dropped = await check_objections(rt, ctx, objections)
        return {"accepted": kept, "discarded": dropped}

    try:
        # Its own stored step: a what-if that leaves the idea and the scores alone reuses the debate.
        debated = await rt.step(ctx, f"{CHALLENGE}.debate", debate_inputs(ctx), debate)
        accepted, discarded = debated["accepted"], debated["discarded"]
    except (ServiceError, ValidationError) as exc:
        if required:
            raise
        out["skipped"] = f"the challenge step failed, the verdict stands unchallenged: {exc}"[:300]
        await rt.event(ctx, "info", agent=f"{ctx.prefix}{CHALLENGE}", message=out["skipped"])
        return out
    adjustments = to_adjustments(accepted)
    if adjustments:
        request = request.model_copy(update={"adjustments": merge_adjustments(request.adjustments, adjustments)})
        recomputed = Verdict.model_validate(await rt.call(ctx, "verdict", "POST", "/verdict", request))
        out["verdict"] = recomputed.model_dump(mode="json")
        out["request"] = request.model_dump(mode="json")
    out["accepted"], out["discarded"] = accepted, discarded
    out["adjustments"] = [adjustment.model_dump(mode="json") for adjustment in adjustments]
    out["claims"] = challenged_claims(verdict, accepted, discarded, focus, ctx.challenged_claim)
    if discarded:
        await rt.event(
            ctx, "info", agent=f"{ctx.prefix}{CHALLENGE}",
            message=f"{len(discarded)} objection(s) discarded: not supported by evidence",
            data={"discarded": [entry["claim"] for entry in discarded]},
        )
    return out


def challenge_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.verdict = Verdict.model_validate(out["verdict"]).model_copy(update={"run_id": ctx.run_id})
    if out.get("request"):
        ctx.request = VerdictRequest.model_validate(out["request"]).model_copy(update={"run_id": ctx.run_id})
    ctx.challenge = {name: out.get(name) for name in ("skipped", "accepted", "discarded", "adjustments", "claims")}
    if out.get("skipped"):
        ctx.cacheable = False


# --------------------------------------------------------------------------- CARD


def card_name(ctx: RunContext) -> str:
    """The same name for every run, so a later challenge or what-if finds the verdict's inputs."""
    return f"{CARD}.{safe_name(ctx.need_idea().idea_id)}.v{ctx.version}"


def card_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {"verdict": ctx.need_verdict().model_dump(mode="json"), "cache_hit": ctx.cache_hit}


async def cited_evidence(rt: Runtime, ctx: RunContext, verdict: Verdict) -> list[EvidenceItem]:
    """The evidence items the card links to: every id a score cites, looked up in kb if this run did not see it."""
    cited = list(dict.fromkeys(eid for score in verdict.scores for eid in score.evidence_ids))
    known = {item.evidence_id: item for item in ctx.evidence}
    missing = [eid for eid in cited if eid not in known]
    if missing:
        try:
            raw = await rt.call(ctx, "kb", "POST", "/cards/lookup", CardLookupRequest(ids=missing))
            known.update(CardLookupResponse.model_validate(raw).found)
        except (ServiceError, ValidationError) as exc:
            await rt.event(ctx, "info", message=f"some evidence links could not be looked up: {exc}")
    return [known[eid] for eid in cited if eid in known]


async def card_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    verdict, idea = ctx.need_verdict(), ctx.need_idea()
    await rt.call(ctx, "profile", "POST", "/verdicts", verdict)
    evidence = [item.model_dump(mode="json") for item in await cited_evidence(rt, ctx, verdict)]
    request = ctx.request.model_dump(mode="json") if ctx.request is not None else None
    out: dict[str, Any] = {
        "idea_id": idea.idea_id, "title": idea.title, "version": ctx.version,
        "verdict": verdict.model_dump(mode="json"), "request": request, "evidence": evidence, "cached": False,
    }
    if ctx.use_cache and ctx.cacheable and not ctx.cache_hit:
        key = ctx.cache_key or await verdict_cache_key(rt, ctx, idea.text)
        if key:
            value = {"verdict": out["verdict"], "request": request, "evidence": evidence}
            try:
                await rt.call(ctx, "profile", "PUT", cache_path(key), value, params={"ttl": VERDICT_CACHE_TTL_S})
                out["cached"] = True
            except ServiceError as exc:
                await rt.event(ctx, "info", message=f"the verdict was not cached: {exc}")
    return out


def card_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    challenge = ctx.challenge
    result: dict[str, Any] = {
        "idea_id": out["idea_id"], "title": out["title"], "version": out["version"],
        "verdict": out["verdict"], "evidence": out["evidence"], "cache_hit": ctx.cache_hit,
        "deep_search": ctx.deep_search, "failed_scorers": ctx.failed_scorers,
        "challenge": {name: challenge.get(name) for name in ("skipped", "accepted", "discarded", "adjustments")},
        "reused_steps": sorted(name for name in ctx.root.reused if name.startswith(ctx.prefix)),
    }
    if ctx.cache_hit:
        result["message"] = "This verdict was served from the cache: the idea, profile and rules are unchanged."
    if ctx.kind == "challenge":
        claims = challenge.get("claims") or []
        result.update({
            "dimension": ctx.focus_dimension or "",
            "claims": claims,
            "defended": [claim for claim in claims if claim["supported"]],
            "removed": [claim for claim in claims if not claim["supported"]],
        })
    ctx.result = result


# --------------------------------------------------------------------------- APPLY_CHANGE (what-if)


def payload_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {"payload": ctx.start.payload}


async def apply_change_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    """Apply a what-would-make-GO option and create the next idea version."""
    payload = ctx.start.payload
    idea_id = str(payload.get("idea_id") or "")
    if not idea_id:
        raise ValueError("a what-if run needs payload.idea_id")
    record = await rt.load_idea(ctx, idea_id)
    latest = await latest_verdict(rt, ctx, idea_id)
    change = resolve_change(payload, latest)
    text = record.text
    if change.mode == "text":
        # The stored text is what the user typed. Like in INTAKE, it passes the input rail before a model sees it.
        request = InputGuardRequest(text=record.text, kind="idea", run_id=ctx.run_id)
        guard = InputGuardResponse.model_validate(await rt.call(ctx, "critic", "POST", "/guard/input", request))
        if not guard.allowed:
            return {"blocked": guard.reason or "the input rail refused this text", "flags": guard.flags}
        # One model call rewrites the idea so that it applies the change, for example a narrower segment.
        rewritten = await rt.llm(
            ctx, "whatif_rewrite", RewriteOut, idea_title=record.title,
            idea_text=guard.cleaned_text.strip() or record.text, change=change.description,
        )
        text = rewritten.text.strip()
    created = await rt.call(
        ctx, "profile", "POST", f"/ideas/{idea_id}/versions", {"text": text, "change_note": change.description[:500]}
    )
    version = int((created or {}).get("version") or latest.version + 1)
    return {
        "idea_id": idea_id, "title": record.title, "text": text, "version": version, "base_run_id": latest.run_id,
        "mode": change.mode, "change": change.description, "profile_updates": change.profile_updates,
        "effort_cap": change.effort_cap,
    }


def apply_change_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    if out.get("blocked"):
        ctx.blocked = str(out["blocked"])
        return
    ctx.idea = IdeaInput(idea_id=out["idea_id"], title=out["title"] or "Untitled idea", text=out["text"])
    ctx.base_text = ctx.idea.text
    ctx.version = int(out["version"])
    ctx.base_run_id = "" if out.get("base_run_id") == ctx.run_id else str(out.get("base_run_id") or "")
    ctx.skip_questions = True  # the idea already went through intake
    updates = out.get("profile_updates") or {}
    if updates:
        # The profile figure changes for this run only, so the result must not be cached under the stored profile.
        ctx.profile = StudentProfile.model_validate({**ctx.need_profile().model_dump(), **updates})
        ctx.use_cache = False
    if out.get("effort_cap") is not None:
        # Holds for this run only: the same text validated later is estimated afresh, so no cache.
        ctx.effort_cap = float(out["effort_cap"])
        ctx.use_cache = False
    if out.get("mode") == "evidence":
        ctx.salt = ctx.run_id  # looking for new evidence: nothing from the earlier run may be reused


# --------------------------------------------------------------------------- LOAD_VERDICT (challenge)


async def load_verdict_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    """Load the idea's latest verdict and the inputs it was computed from."""
    payload = ctx.start.payload
    idea_id = str(payload.get("idea_id") or "")
    dimension = payload.get("dimension")
    if not idea_id:
        raise ValueError("a challenge run needs payload.idea_id")
    if dimension is not None and dimension not in DIMENSIONS:
        raise ValueError(f"unknown dimension {dimension!r}")
    record = await rt.load_idea(ctx, idea_id)
    latest = await latest_verdict(rt, ctx, idea_id)
    stored: Any = None
    if latest.run_id:
        step = f"{CARD}.{safe_name(idea_id)}.v{latest.version}"
        raw = await rt.call(ctx, "profile", "GET", f"/runs/{latest.run_id}/steps/{step}", allow_404=True)
        stored = StepRecord.model_validate(raw).output if raw is not None else None
    if not isinstance(stored, dict) or not stored.get("request"):
        raise ValueError("the inputs of this verdict are no longer stored, so it cannot be recomputed: validate again")
    return {
        "idea_id": idea_id, "title": record.title, "text": record.text, "version": latest.version,
        "verdict": latest.model_dump(mode="json"), "request": stored["request"],
        "evidence": stored.get("evidence") or [], "dimension": dimension, "claim": str(payload.get("claim") or ""),
    }


def load_verdict_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.idea = IdeaInput(idea_id=out["idea_id"], title=out["title"] or "Untitled idea", text=out["text"])
    ctx.base_text = ctx.idea.text
    ctx.version = int(out["version"])
    ctx.verdict = Verdict.model_validate(out["verdict"]).model_copy(update={"run_id": ctx.run_id})
    ctx.request = VerdictRequest.model_validate(out["request"]).model_copy(update={"run_id": ctx.run_id})
    ctx.evidence = [EvidenceItem.model_validate(item) for item in out.get("evidence") or []]
    ctx.focus_dimension = out.get("dimension")
    ctx.challenged_claim = str(out.get("claim") or "")


VALIDATE_HANDLERS: dict[str, StateHandler] = {
    INTAKE: StateHandler(intake_inputs, intake_run, intake_apply),
    EVIDENCE: StateHandler(evidence_inputs, evidence_run, evidence_apply),
    SCORE: StateHandler(score_inputs, score_run, score_apply),
    VERDICT: StateHandler(verdict_inputs, verdict_run, verdict_apply),
    CHALLENGE: StateHandler(challenge_inputs, challenge_run, challenge_apply),
    CARD: StateHandler(card_inputs, card_run, card_apply, name=card_name, prefixed=False),
    APPLY_CHANGE: StateHandler(payload_inputs, apply_change_run, apply_change_apply),
    LOAD_VERDICT: StateHandler(payload_inputs, load_verdict_run, load_verdict_apply),
}
