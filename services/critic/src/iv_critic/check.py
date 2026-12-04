"""Claim check: a claim stands only if evidence that exists in the knowledge base supports it.

Order per claim: no evidence id -> unsupported. Unknown evidence id -> unsupported, listed in
`missing_ids`. Otherwise a cheap lexical overlap is measured, then a judge model decides.
Every failure on the way (lookup, judge call, judge output) leaves the claim unsupported: fail closed.
"""

from __future__ import annotations

import asyncio
import logging
import re

from prometheus_client import Counter
from pydantic import ValidationError

from ivcommon.clients import ServiceError, llm_json, post
from ivcommon.schemas import (
    CardLookupRequest,
    CardLookupResponse,
    CheckRequest,
    CheckResponse,
    Claim,
    ClaimResult,
    EvidenceItem,
    Model,
)
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import CriticConfig
from .prompts import data_block, load_prompt

log = logging.getLogger("iv_critic")

CLAIMS = Counter("iv_critic_claims_total", "Claims checked", ["result"])
UNSUPPORTED = Counter("iv_critic_unsupported_claims_total", "Claims found unsupported, by cause", ["cause"])

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORD_TEXT = (
    "a an and are as at be been but by can for from had has have in into is it its more most no not of on or "
    "so than that the their there these this to was were which will with would already also very"
)
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())


class JudgeOutput(Model):
    supported: bool
    reason: str


def _words(text: str) -> set[str]:
    found = (word for word in _WORD.findall(text.lower()) if len(word) > 2 and word not in _STOPWORDS)
    return {word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word for word in found}


def lexical_overlap(claim: str, quotes: list[str]) -> float:
    """Share of the claim's content words that appear in its evidence. Cheap, and blind to paraphrase."""
    claim_words = _words(claim)
    if not claim_words:
        return 0.0
    return round(len(claim_words & _words(" ".join(quotes))) / len(claim_words), 2)


async def _lookup(ids: list[str], tracer: Tracer, run_id: str, parent_step: int | None) -> CardLookupResponse:
    async with tracer.step(run_id, "critic", "tool_call", tool="kb.lookup", input={"ids": ids}, parent_step=parent_step) as span:
        raw = await post(f"{settings.kb_url}/cards/lookup", CardLookupRequest(ids=ids))
        lookup = CardLookupResponse.model_validate(raw)
        span.set(output={"found": len(lookup.found), "missing": lookup.missing})
    return lookup


async def check_claims(request: CheckRequest, cfg: CriticConfig, tracer: Tracer) -> CheckResponse:
    prompt = load_prompt("judge")
    run_id = request.run_id
    limit = asyncio.Semaphore(max(1, cfg.concurrency))
    step_input = {"prompt": prompt.ref, "claims": [claim.id for claim in request.claims]}

    async with tracer.step(run_id, "critic", "decision", tool="check", input=step_input, parent_step=request.parent_step) as root:
        ids = list(dict.fromkeys(evidence_id for claim in request.claims for evidence_id in claim.evidence_ids))
        found: dict[str, EvidenceItem] = {}
        lookup_error = ""
        if ids:
            try:
                found = (await _lookup(ids, tracer, run_id, root.step_id)).found
            except (ServiceError, ValidationError) as exc:
                lookup_error = type(exc).__name__
                log.warning("evidence lookup failed, all claims treated as unsupported: %s", lookup_error)

        def unsupported(claim: Claim, cause: str, reason: str, missing: list[str] | None = None) -> ClaimResult:
            CLAIMS.labels("unsupported").inc()
            UNSUPPORTED.labels(cause).inc()
            return ClaimResult(id=claim.id, supported=False, reason=reason, missing_ids=missing or [])

        async def one(claim: Claim) -> ClaimResult:
            if not claim.evidence_ids:
                return unsupported(claim, "no_evidence_id", "no evidence id: a claim must cite the evidence it rests on")
            if lookup_error:
                return unsupported(claim, "lookup_failed", f"evidence could not be looked up ({lookup_error}), treated as unsupported")
            missing = [evidence_id for evidence_id in dict.fromkeys(claim.evidence_ids) if evidence_id not in found]
            if missing:
                return unsupported(claim, "unknown_evidence_id", f"unknown evidence id: {', '.join(missing)}", missing)

            evidence = [found[evidence_id] for evidence_id in dict.fromkeys(claim.evidence_ids)]
            overlap = lexical_overlap(claim.text, [item.quote for item in evidence])
            lexical = f"lexical overlap {overlap:.2f}{' (low)' if overlap < cfg.low_overlap else ''}"
            payload = {
                "claim": claim.text,
                "dimension": claim.dimension,
                "evidence": [{"evidence_id": item.evidence_id, "source": item.source, "quote": item.quote} for item in evidence],
            }
            try:
                async with limit:
                    verdict, _ = await llm_json(
                        agent="critic",
                        system=prompt.system,
                        user=prompt.render(data=data_block(payload, limit=cfg.max_quote_chars)),
                        schema=JudgeOutput,
                        run_id=run_id,
                        tier="judge",
                        parent_step=root.step_id,
                        max_tokens=200,
                        temperature=0.0,
                    )
            except Exception as exc:  # fail closed: a claim nobody could judge is not a supported claim
                return unsupported(claim, "judge_failed", f"{lexical}; judge unavailable ({type(exc).__name__}), treated as unsupported")
            why = " ".join(verdict.reason.split())[: cfg.max_reason_chars]
            if not verdict.supported:
                return unsupported(claim, "judge_rejected", f"{lexical}; judge: not supported - {why}")
            CLAIMS.labels("supported").inc()
            return ClaimResult(id=claim.id, supported=True, reason=f"{lexical}; judge: supported - {why}")

        results = list(await asyncio.gather(*(one(claim) for claim in request.claims)))
        root.set(output={"supported": [r.id for r in results if r.supported], "unsupported": [r.id for r in results if not r.supported]})
    return CheckResponse(results=results)
