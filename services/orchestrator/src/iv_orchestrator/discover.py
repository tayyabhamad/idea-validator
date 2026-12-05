"""Handlers for the Discover states.

REQUEST and NICHES run once. IDEATE, GAP_ANALYSIS, SKEPTIC and CRITIC form one debate round and
repeat while too few ideas survive, up to `debate.max_rounds`. Each survivor then goes through
the Validate states EVIDENCE to CARD, a few at a time, and RANK orders the results.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ivcommon.schemas import (
    DIMENSION_NAMES,
    Gap,
    GeneratedIdea,
    IdeaInput,
    IdeasPayload,
    IdeateRequest,
    InputGuardRequest,
    InputGuardResponse,
    Niche,
    SkepticRequest,
    Verdict,
)

from .context import NeedsApproval, RunContext, StateHandler
from .machine import CRITIC, GAP_ANALYSIS, IDEATE, NICHES, RANK, REQUEST, SKEPTIC, SURVIVOR_STATES, VALIDATE_SURVIVORS
from .models import DebateObjection, DebateObjections, IdeaRecord
from .services import BudgetExceeded
from .validate import check_objections, profile_view

if TYPE_CHECKING:
    from .runtime import Runtime

VERDICT_ORDER: dict[str, int] = {"GO": 0, "PIVOT": 1, "NO-GO": 2, "INSUFFICIENT_EVIDENCE": 3}
# Without a `fatal` mark from the Skeptic, an objection defeats an idea only on these dimensions
# and only with strong evidence, read here as at least two evidence items.
FATAL_DIMENSIONS = frozenset({"demand_pain", "competition", "risk"})
STRONG_EVIDENCE_ITEMS = 2
NICHES_TOP_K = 3
VARIETY_K = 3  # niches outside the profile's interests, when the run explores
GAPS_LIMIT = 20
# Two ideas sharing more than this share of their content words (title, target user, first sentence of the
# pitch) are the same idea; the later one is dropped before validation.
SAME_IDEA_OVERLAP = 0.5
_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "who", "what", "where", "when", "their",
    "they", "them", "get", "gets", "can", "your", "you", "our", "its", "are", "was", "has", "have", "not",
    "but", "all", "any", "each", "one", "two", "use", "uses", "used", "using", "via", "per", "tool", "tools",
    "app", "apps", "platform", "helps", "help", "lets", "let", "make", "makes",
})
# Evidence references such as "[card_da0cb853#c2]" in generated text. The ids stay in gap_evidence_ids.
_EVIDENCE_REF = re.compile(r"\s*\[card_[A-Za-z0-9]+#c\d+\]")
DEFAULT_WISH = "software project ideas a student can build"


# --------------------------------------------------------------------------- pure helpers


def is_defeating(objection: Mapping[str, Any]) -> bool:
    """Does this objection, already found supported by the Critic, defeat its idea?"""
    fatal = objection.get("fatal")
    if fatal is not None:
        return bool(fatal)
    return (
        objection.get("dimension") in FATAL_DIMENSIONS
        and len(objection.get("evidence_ids") or []) >= STRONG_EVIDENCE_ITEMS
    )


def idea_text(idea: GeneratedIdea) -> str:
    """A generated idea written out as the text the validators score."""
    parts = [idea.pitch.strip()]
    if idea.target_user:
        parts.append(f"Target user: {idea.target_user}.")
    if idea.core_features:
        parts.append("Core features: " + "; ".join(idea.core_features) + ".")
    if idea.complaints:
        parts.append("Complaints it answers: " + "; ".join(idea.complaints) + ".")
    # The Ideator's own guess at the hours (est_hours) is left out: the feasibility scorer makes the
    # estimate the verdict uses, and the card shows that one at the feasibility gate.
    return _EVIDENCE_REF.sub("", " ".join(part for part in parts if part))


def unique_refs(ideas: list[GeneratedIdea], taken: set[str], round_no: int) -> list[GeneratedIdea]:
    """Refs must be unique within the run, also across rounds."""
    out: list[GeneratedIdea] = []
    used = set(taken)
    for number, idea in enumerate(ideas, start=1):
        ref = idea.ref
        if not ref or ref in used:
            ref = f"r{round_no}i{number}"
            while ref in used:
                ref += "x"
        used.add(ref)
        out.append(idea if ref == idea.ref else idea.model_copy(update={"ref": ref}))
    return out


def idea_words(idea: GeneratedIdea) -> set[str]:
    """Content words of the title, the target user and the pitch's first sentence, plurals folded."""
    text = " ".join([idea.title, idea.target_user, re.split(r"(?<=[.!?])\s", idea.pitch.strip(), maxsplit=1)[0]])
    words: set[str] = set()
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in _STOP_WORDS or (len(word) < 3 and not word.isdigit()):
            continue
        if word.endswith("ies") and len(word) > 4:
            word = word[:-3] + "y"
        elif word.endswith(("ches", "shes", "sses", "xes")):
            word = word[:-2]
        elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
            word = word[:-1]
        words.add(word)
    return words


def same_idea(a: GeneratedIdea, b: GeneratedIdea, threshold: float = SAME_IDEA_OVERLAP) -> bool:
    """Do two generated ideas describe the same product for the same people? Word overlap (Jaccard)."""
    left, right = idea_words(a), idea_words(b)
    if not left or not right:
        return False
    return len(left & right) / len(left | right) > threshold


def short_reason(verdict: Verdict) -> str:
    """One line for a ranked idea: the reason that decided the verdict, not just the first one listed."""
    reasons = verdict.reasons
    decided = next((r for r in reasons if " gate failed" in r or r.startswith("Confidence is too low")), None)
    if decided is None:
        line = next((r for r in reasons if r.startswith(("Score is", "Below the floor"))), None)
        if line is not None:
            decided = f"{verdict.score:g} of 100. {line}" if verdict.score is not None else line
            if verdict.verdict == "GO" and verdict.weakest_dimension:
                decided += f" Weakest: {DIMENSION_NAMES.get(verdict.weakest_dimension, verdict.weakest_dimension)}."
    if decided is not None:
        return decided[:240]
    if verdict.verdict == "GO" and verdict.score is not None:
        return f"Scores {verdict.score:g} of 100 and passes every gate."
    if verdict.verdict == "PIVOT" and verdict.weakest_dimension:
        return f"Close, but weakest on {DIMENSION_NAMES.get(verdict.weakest_dimension, verdict.weakest_dimension)}."
    failed = [f"{gate}: {verdict.gate_details.get(gate, 'failed')}" for gate, state in verdict.gates.items() if state == "fail"]
    return ("; ".join(failed) or "; ".join(verdict.missing) or (reasons[0] if reasons else verdict.verdict))[:240]


def rank_ideas(validated: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Order by verdict (GO, PIVOT, NO-GO, INSUFFICIENT_EVIDENCE), then by score. Returns (ranked, failed).

    An idea whose validation failed has no verdict, so it is listed apart and never ranked.
    """
    scored = [entry for entry in validated if isinstance(entry.get("verdict"), dict)]
    failed = [
        {"ref": entry.get("ref", ""), "title": entry.get("title", ""), "error": entry.get("error", "no verdict")}
        for entry in validated if not isinstance(entry.get("verdict"), dict)
    ]
    scored.sort(key=lambda entry: (
        VERDICT_ORDER.get(entry["verdict"].get("verdict"), len(VERDICT_ORDER)),
        -(entry["verdict"].get("score") or 0.0),
        entry.get("title", ""),
    ))
    ranked = []
    for rank, entry in enumerate(scored, start=1):
        card = Verdict.model_validate(entry["verdict"])
        ranked.append({
            "rank": rank, "idea_id": entry.get("idea_id", ""), "ref": entry.get("ref", ""),
            "title": entry.get("title", ""), "pitch": entry.get("pitch", ""),
            "verdict": card.verdict, "stability": card.stability, "score": card.score, "confidence": card.confidence,
            "reason": short_reason(card), "card": entry["verdict"], "evidence": entry.get("evidence") or [],
        })
    return ranked, failed


def _dump(ideas: list[GeneratedIdea]) -> list[dict[str, Any]]:
    return [idea.model_dump(mode="json") for idea in ideas]


def _round(ctx: RunContext) -> int:
    return ctx.rounds_done + 1


def _round_name(state: str) -> Any:
    return lambda ctx: f"{state}.r{_round(ctx)}"


# --------------------------------------------------------------------------- REQUEST, NICHES


def request_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {"wish": ctx.wish}


async def request_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    if not ctx.wish.strip():
        return {"wish": ""}
    request = InputGuardRequest(text=ctx.wish, kind="niche", run_id=ctx.run_id)
    guard = InputGuardResponse.model_validate(await rt.call(ctx, "critic", "POST", "/guard/input", request))
    if not guard.allowed:
        return {"blocked": guard.reason or "the input rail refused this text", "flags": guard.flags}
    return {"wish": guard.cleaned_text.strip() or ctx.wish}


def request_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    if out.get("blocked"):
        ctx.blocked = str(out["blocked"])
    else:
        ctx.wish = str(out.get("wish") or "")


def variety_niches(all_niches: list[Niche], matched: list[Niche], seed: str, k: int = VARIETY_K) -> list[Niche]:
    """`k` niches outside the matched ones, for more varied ideas.

    The order comes from a hash of the run id with the niche id: the same run always picks the same
    niches (a replay gives the same result), and different runs pick different ones.
    """
    taken = {niche.id for niche in matched}
    pool = [niche for niche in all_niches if niche.id not in taken]
    pool.sort(key=lambda niche: hashlib.sha256(f"{seed}:{niche.id}".encode()).hexdigest())
    return pool[:k]


def spread_gaps(gaps: list[Gap], niche_ids: list[str], limit: int = GAPS_LIMIT) -> list[Gap]:
    """Take the gaps in turns, one niche after another, so one niche with many gaps cannot fill the list."""
    by_niche: dict[str, list[Gap]] = {niche_id: [] for niche_id in niche_ids}
    for gap in gaps:  # already ordered best first
        if gap.niche_id in by_niche:
            by_niche[gap.niche_id].append(gap)
    out: list[Gap] = []
    depth = 0
    while len(out) < limit and any(len(items) > depth for items in by_niche.values()):
        for niche_id in niche_ids:
            items = by_niche[niche_id]
            if depth < len(items) and len(out) < limit:
                out.append(items[depth])
        depth += 1
    return out


def niches_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    profile = ctx.need_profile()
    return {"wish": ctx.wish, "interests": profile.interests, "skills": profile.skills, "explore": ctx.explore}


async def niches_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    profile = ctx.need_profile()
    text = ctx.wish or ", ".join(profile.interests) or ", ".join(profile.skills) or DEFAULT_WISH
    body = {"text": text, "interests": profile.interests, "top_k": NICHES_TOP_K}
    niches = [Niche.model_validate(item) for item in await rt.call(ctx, "analyst", "POST", "/niches/match", body) or []]
    variety: list[Niche] = []
    if ctx.explore:
        everything = [Niche.model_validate(item) for item in await rt.call(ctx, "analyst", "GET", "/niches") or []]
        variety = variety_niches(everything, niches, ctx.run_id)
    chosen = niches + variety
    gaps: list[Gap] = []
    if chosen:
        ids = [niche.id for niche in chosen]
        # At most a few gaps per niche (analyst config), so this many covers every chosen niche.
        params = {"niche_ids": ",".join(ids), "limit": GAPS_LIMIT * 2}
        found = [Gap.model_validate(item) for item in await rt.call(ctx, "analyst", "GET", "/gaps", params=params) or []]
        gaps = spread_gaps(found, ids)
    return {
        "niches": [niche.model_dump(mode="json") for niche in chosen],
        "variety_niche_ids": [niche.id for niche in variety],
        "gaps": [gap.model_dump(mode="json") for gap in gaps],
    }


def niches_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.niches = [Niche.model_validate(item) for item in out.get("niches") or []]
    ctx.variety_niche_ids = [str(item) for item in out.get("variety_niche_ids") or []]
    ctx.gaps = [Gap.model_validate(item) for item in out.get("gaps") or []]


# --------------------------------------------------------------------------- one debate round


def ideate_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {
        "round": _round(ctx), "wish": ctx.wish, "profile": profile_view(ctx.need_profile()),
        "niches": [niche.id for niche in ctx.niches], "gaps": [gap.id for gap in ctx.gaps],
        "previous": [idea.ref for idea in ctx.survivors], "dropped": [entry["reason"] for entry in ctx.dropped],
        "n": rt.budgets.debate.ideas_per_round, "budget_declined": ctx.budget_declined,
    }


async def ideate_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    if ctx.budget_declined:
        return {"ideas": []}
    request = IdeateRequest(
        run_id=ctx.run_id, profile=ctx.need_profile(), niches=ctx.niches, gaps=ctx.gaps, wish=ctx.wish,
        variety_niche_ids=ctx.variety_niche_ids,
        n=rt.budgets.debate.ideas_per_round, round=_round(ctx), previous=ctx.survivors,
        # Why earlier ideas were dropped, so the Ideator does not walk into the same objection again.
        dropped_reasons=[f"{entry['title']}: {entry['reason']}" for entry in ctx.dropped],
        parent_step=rt.current_step(),
    )
    payload = IdeasPayload.model_validate(await rt.call(ctx, "ideation", "POST", "/ideate", request))
    taken = {idea.ref for idea in ctx.survivors} | {str(entry["ref"]) for entry in ctx.dropped}
    return {"ideas": _dump(unique_refs(payload.ideas, taken, _round(ctx)))}


def ideas_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.round_ideas = [GeneratedIdea.model_validate(item) for item in out.get("ideas") or []]


def round_ideas_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {"ideas": _dump(ctx.round_ideas), "budget_declined": ctx.budget_declined}


async def gap_analysis_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    if not ctx.round_ideas or ctx.budget_declined:
        return {"ideas": _dump(ctx.round_ideas)}
    request = IdeasPayload(
        run_id=ctx.run_id, profile=ctx.need_profile(), ideas=ctx.round_ideas, parent_step=rt.current_step()
    )
    payload = IdeasPayload.model_validate(await rt.call(ctx, "ideation", "POST", "/gaps", request))
    enriched = {idea.ref: idea for idea in payload.ideas}
    # The Gap Analyst adds to ideas; it does not get to add or remove any.
    return {"ideas": _dump([enriched.get(idea.ref, idea) for idea in ctx.round_ideas])}


async def skeptic_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    if not ctx.round_ideas or ctx.budget_declined:
        return {"objections": []}
    request = SkepticRequest(run_id=ctx.run_id, ideas=ctx.round_ideas, parent_step=rt.current_step())
    raw = await rt.call(ctx, "ideation", "POST", "/skeptic", request)
    refs = {idea.ref for idea in ctx.round_ideas}
    objections = [o for o in DebateObjections.model_validate(raw).objections if o.ref in refs]
    return {"objections": [objection.model_dump(mode="json") for objection in objections]}


def skeptic_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.round_objections = list(out.get("objections") or [])


def critic_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {
        "round": _round(ctx), "ideas": _dump(ctx.round_ideas), "objections": ctx.round_objections,
        "budget_declined": ctx.budget_declined,
    }


async def critic_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    """Keep the objections the evidence supports. An idea with a supported, defeating objection is dropped."""
    objections = [DebateObjection.model_validate(item) for item in ctx.round_objections]
    accepted: list[dict[str, Any]] = []
    discarded: list[dict[str, Any]] = []
    if objections and not ctx.budget_declined:
        accepted, discarded = await check_objections(rt, ctx, objections)
    defeated: dict[str, dict[str, Any]] = {}
    for entry in accepted:
        if is_defeating(entry):
            defeated.setdefault(entry["ref"], entry)
    dropped: list[dict[str, Any]] = []
    survivors: list[GeneratedIdea] = []
    kept = list(ctx.survivors)  # earlier rounds' survivors, then this round's as they are kept
    for idea in ctx.round_ideas:
        if idea.ref in defeated:
            entry = defeated[idea.ref]
            dropped.append({
                "ref": idea.ref, "title": idea.title, "round": _round(ctx), "dimension": entry["dimension"],
                "reason": entry["claim"], "evidence_ids": entry["evidence_ids"],
            })
            continue
        twin = next((other for other in kept if same_idea(idea, other)), None)
        if twin is not None:  # validating it again would cost a full run and list the same idea twice
            dropped.append({
                "ref": idea.ref, "title": idea.title, "round": _round(ctx), "dimension": "differentiation",
                "reason": f"repeats \"{twin.title}\"", "evidence_ids": [],
            })
            continue
        kept.append(idea)
        survivors.append(idea)
    for entry in dropped:
        await rt.event(
            ctx, "info", agent=CRITIC, message=f"dropped \"{entry['title']}\": {entry['reason']}", data=entry
        )
    return {
        "round": _round(ctx),
        "survivors": _dump(survivors),
        "dropped": dropped,
        "accepted": len(accepted),
        "discarded": len(discarded),
    }


def critic_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.survivors.extend(GeneratedIdea.model_validate(item) for item in out.get("survivors") or [])
    ctx.dropped.extend(out.get("dropped") or [])
    ctx.rounds_done = int(out["round"])
    ctx.round_ideas, ctx.round_objections = [], []


# --------------------------------------------------------------------------- VALIDATE_SURVIVORS, RANK


def survivors_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    chosen = ctx.survivors[: rt.budgets.debate.max_survivors]
    return {
        "survivors": _dump(chosen), "profile": profile_view(ctx.need_profile()),
        "budget_declined": ctx.budget_declined,
    }


async def validate_survivor(rt: Runtime, ctx: RunContext, idea: GeneratedIdea) -> dict[str, Any]:
    """Store one survivor as a generated idea, then run the Validate states EVIDENCE to CARD for it."""
    child = ctx.child(idea.ref)
    text = idea_text(idea)

    async def create() -> dict[str, Any]:
        body = {
            "user_id": ctx.user_id, "title": idea.title[:200] or "Untitled idea", "text": text,
            "source": "generated", "change_note": "generated by a Discover run",
        }
        record = IdeaRecord.model_validate(await rt.call(ctx, "profile", "POST", "/ideas", body))
        return {"idea_id": record.id, "version": max(1, record.version)}

    # A stored step, so that continuing after an approval does not create the idea twice.
    created = await rt.step(child, "CREATE", {"title": idea.title, "text": text}, create)
    child.idea = IdeaInput(idea_id=created["idea_id"], title=idea.title or "Untitled idea", text=text)
    child.base_text, child.version = text, int(created.get("version") or 1)
    for state in SURVIVOR_STATES:
        await rt.run_state(child, state)
    result = child.result or {}
    return {
        "ref": idea.ref, "idea_id": child.idea.idea_id, "title": idea.title, "pitch": idea.pitch,
        "verdict": result.get("verdict"), "evidence": result.get("evidence") or [],
        "challenge": result.get("challenge") or {},
    }


async def survivors_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    chosen = ctx.survivors[: rt.budgets.debate.max_survivors]
    gate = asyncio.Semaphore(rt.budgets.limits.parallel_validations)

    async def one(idea: GeneratedIdea) -> dict[str, Any]:
        async with gate:
            return await validate_survivor(rt, ctx, idea)

    outcomes = await asyncio.gather(*(one(idea) for idea in chosen), return_exceptions=True)
    # A pause in one validation pauses the run. What the others finished is stored and reused afterwards.
    pause = next((o for o in outcomes if isinstance(o, NeedsApproval | BudgetExceeded)), None)
    if pause is not None:
        raise pause
    validated: list[dict[str, Any]] = []
    for idea, outcome in zip(chosen, outcomes, strict=True):
        if isinstance(outcome, Exception):
            error = f"{type(outcome).__name__}: {outcome}"[:300]
            await rt.event(ctx, "info", agent=VALIDATE_SURVIVORS, message=f"validation of \"{idea.title}\" failed: {error}")
            validated.append({"ref": idea.ref, "title": idea.title, "pitch": idea.pitch, "error": error})
        elif isinstance(outcome, BaseException):
            raise outcome
        else:
            validated.append(outcome)
    if chosen and all("error" in entry for entry in validated):
        raise RuntimeError(f"no survivor could be validated: {validated[0]['error']}")
    return {"validated": validated}


def survivors_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.validated = list(out.get("validated") or [])


def rank_inputs(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    return {"validated": ctx.validated, "dropped": ctx.dropped, "rounds": ctx.rounds_done}


async def rank_run(rt: Runtime, ctx: RunContext) -> dict[str, Any]:
    ranked, failed = rank_ideas(ctx.validated)
    message = "" if ranked else "No idea survived the debate and validation. Try a different wish or widen your interests."
    return {"ideas": ranked, "failed": failed, "dropped": ctx.dropped, "rounds": ctx.rounds_done, "message": message}


def rank_apply(ctx: RunContext, out: dict[str, Any]) -> None:
    ctx.result = {**out, "reused_steps": sorted(ctx.reused)}


DISCOVER_HANDLERS: dict[str, StateHandler] = {
    REQUEST: StateHandler(request_inputs, request_run, request_apply),
    NICHES: StateHandler(niches_inputs, niches_run, niches_apply),
    IDEATE: StateHandler(ideate_inputs, ideate_run, ideas_apply, name=_round_name(IDEATE)),
    GAP_ANALYSIS: StateHandler(round_ideas_inputs, gap_analysis_run, ideas_apply, name=_round_name(GAP_ANALYSIS)),
    SKEPTIC: StateHandler(round_ideas_inputs, skeptic_run, skeptic_apply, name=_round_name(SKEPTIC)),
    CRITIC: StateHandler(critic_inputs, critic_run, critic_apply, name=_round_name(CRITIC)),
    VALIDATE_SURVIVORS: StateHandler(survivors_inputs, survivors_run, survivors_apply),
    RANK: StateHandler(rank_inputs, rank_run, rank_apply),
}
