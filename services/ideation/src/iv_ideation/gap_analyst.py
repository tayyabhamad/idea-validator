"""Gap Analyst: adds complaints and missing features to each idea, each tied to evidence it just retrieved."""

from __future__ import annotations

import asyncio

from prometheus_client import Counter

from ivcommon.clients import llm_json
from ivcommon.schemas import GeneratedIdea, IdeasPayload, Model
from ivcommon.trace import Tracer

from . import kb
from .config import LIMITS
from .prompts import data_block, load_prompt
from .text import one_line

COMPLAINTS = Counter("iv_ideation_complaints_total", "Complaints proposed by the Gap Analyst", ["outcome"])


class ComplaintDraft(Model):
    text: str
    evidence_id: str


class GapAnalystOutput(Model):
    complaints: list[ComplaintDraft]


async def analyse_gaps(payload: IdeasPayload, tracer: Tracer) -> IdeasPayload:
    prompt = load_prompt("gap_analyst")
    run_id = payload.run_id
    limit = asyncio.Semaphore(LIMITS.concurrency)
    step_input = {"prompt": prompt.ref, "ideas": [idea.ref for idea in payload.ideas]}

    async with tracer.step(run_id, "gap_analyst", "decision", tool="gaps", input=step_input, parent_step=payload.parent_step) as root:
        added: dict[str, int] = {}

        async def one(idea: GeneratedIdea) -> GeneratedIdea:
            async with limit:
                hits = await kb.search(
                    tracer, run_id, "gap_analyst", f"{idea.title}. {idea.pitch} {idea.target_user}",
                    kinds=["complaint"], top_k=LIMITS.search_top_k, parent_step=root.step_id,
                )
                if not hits:  # nothing was retrieved, so there is nothing to cite and nothing to add
                    added[idea.ref] = 0
                    return idea
                idea_data = {"title": idea.title, "pitch": idea.pitch, "target_user": idea.target_user,
                             "core_features": idea.core_features, "already_listed": idea.complaints}
                reply, _ = await llm_json(
                    agent="gap_analyst",
                    system=prompt.system,
                    user=prompt.render(max=LIMITS.max_complaints, data=data_block({"idea": idea_data, "complaints_found": kb.evidence_rows(hits)})),
                    schema=GapAnalystOutput,
                    run_id=run_id,
                    parent_step=root.step_id,
                    max_tokens=500,
                )
            retrieved = {hit.evidence_id for hit in hits}
            complaints = list(idea.complaints)
            evidence_ids = list(idea.gap_evidence_ids)
            count = 0
            for draft in reply.complaints:
                text = one_line(draft.text, 240)
                line = f"{text} [{draft.evidence_id}]"
                if not text or draft.evidence_id not in retrieved or line in complaints or count >= LIMITS.max_complaints:
                    COMPLAINTS.labels("discarded").inc()  # no evidence from this search, a repeat, or one too many
                    continue
                COMPLAINTS.labels("kept").inc()
                complaints.append(line)
                count += 1
                if draft.evidence_id not in evidence_ids:
                    evidence_ids.append(draft.evidence_id)
            added[idea.ref] = count
            return idea.model_copy(update={"complaints": complaints, "gap_evidence_ids": evidence_ids})

        ideas = list(await asyncio.gather(*(one(idea) for idea in payload.ideas)))
        root.set(output={"added": added})
    return IdeasPayload(run_id=run_id, profile=payload.profile, ideas=ideas, parent_step=payload.parent_step)
