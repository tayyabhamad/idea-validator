"""Runs a workflow.

The runtime owns everything around the handlers: it creates the run and saves its `RunStatus`
in the profile service, sets the budget caps, runs one handler per state, stores each result
with a hash of its inputs and reuses a stored result when the hash is unchanged, pauses a run
that needs an answer or an approval, and ends a run as `failed` when anything else goes wrong.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from prometheus_client import Counter
from pydantic import BaseModel

from ivcommon.clients import ServiceError, llm_json
from ivcommon.schemas import ApprovalPrompt, BudgetState, IdeaInput, RunEvent, RunStart, RunStatus, StudentProfile
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import Budgets, load_budgets, load_prompt
from .context import BUDGET_KEY, NeedsAnswer, NeedsApproval, Pending, RunContext, StateHandler
from .discover import DISCOVER_HANDLERS
from .intake import HOURS, parse_hours_answer, with_answers
from .machine import (
    COSTLY,
    DONE,
    FAILED,
    FLOWS,
    INITIAL,
    TERMINAL,
    WAITING,
    WAITING_ANSWER,
    WAITING_APPROVAL,
    next_state,
    over_budget,
    status_for,
)
from .models import IdeaRecord, StepRecord
from .services import AGENT, BudgetExceeded, HttpTransport, Transport, budget_error, call_service
from .validate import VALIDATE_HANDLERS

log = logging.getLogger("iv_orchestrator")

RUNS = Counter("iv_orch_runs_total", "Runs by kind and how they ended or paused", ["kind", "status"])
STEPS = Counter("iv_orch_steps_total", "Workflow steps that ran or were reused", ["result"])
APPROVALS = Counter("iv_orch_approvals_total", "Approval decisions", ["decision"])

CONTEXT_STEP = "_context"  # the stored pause: what another process needs to continue the run
PATCH_FIELDS = ("status", "state", "questions", "approval", "result", "spend", "error")

LLMFn = Callable[..., Awaitable[BaseModel]]
_parent_step: ContextVar[int | None] = ContextVar("iv_orch_parent_step", default=None)


class RunNotFound(LookupError):
    pass


class RunConflict(RuntimeError):
    """The request does not fit the run's current state."""


async def hosted_llm(
    *, agent: str, system: str, user: str, schema: type[BaseModel], run_id: str, parent_step: int | None
) -> BaseModel:
    parsed, _ = await llm_json(
        agent=agent, system=system, user=user, schema=schema, run_id=run_id, parent_step=parent_step
    )
    return parsed


def input_hash(name: str, inputs: dict[str, Any], salt: str = "") -> str:
    """Hash of a step's inputs, with the prompt and rubric versions that shape its output."""
    canonical = json.dumps(
        {"step": name, "inputs": inputs, "salt": salt,
         "rubrics": settings.rubrics_version, "prompts": settings.prompts_version},
        sort_keys=True, default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def brief(value: Any, depth: int = 0) -> Any:
    """A short form of a step result for the trace: counts instead of long lists."""
    if isinstance(value, str):
        return value if len(value) <= 200 else value[:200] + "..."
    if isinstance(value, list):
        return {"count": len(value)}
    if isinstance(value, dict):
        if depth >= 2:
            return {"keys": len(value)}
        return {key: brief(item, depth + 1) for key, item in value.items()}
    return value


def result_summary(kind: str, result: dict[str, Any] | None) -> dict[str, Any]:
    """The verdicts a run ended with. Written to the trace; the replay command compares it."""
    cards: list[tuple[str, Any]] = []
    if result:
        if kind == "discover":
            cards = [(str(idea.get("title", "")), idea.get("card")) for idea in result.get("ideas", [])]
        else:
            cards = [(str(result.get("title", "")), result.get("verdict"))]
    verdicts = [
        {
            "idea_id": card.get("idea_id", ""),
            "title": title,
            "verdict": card.get("verdict"),
            "stability": card.get("stability"),
            "score": card.get("score"),
            "confidence": card.get("confidence"),
            "scores": {item.get("dimension"): item.get("score") for item in card.get("scores", [])},
        }
        for title, card in cards
        if isinstance(card, dict)
    ]
    return {"kind": kind, "verdicts": verdicts, "cache_hit": bool(result and result.get("cache_hit"))}


class Runtime:
    def __init__(
        self,
        *,
        budgets: Budgets | None = None,
        tracer: Tracer | None = None,
        transport: Transport | None = None,
        llm: LLMFn | None = None,
        handlers: dict[str, StateHandler] | None = None,
    ) -> None:
        self.budgets = budgets or load_budgets()
        self.tracer = tracer or Tracer("orchestrator")
        self.transport = transport or HttpTransport()
        self._llm = llm or hosted_llm
        self.handlers = handlers or {**VALIDATE_HANDLERS, **DISCOVER_HANDLERS}
        self._runs: dict[str, RunContext] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    # ================================================================== public API

    async def start(self, start: RunStart) -> RunStatus:
        """Accept a run and execute it in the background."""
        if start.kind not in FLOWS:
            raise ValueError(f"unknown run kind {start.kind!r}")
        existing = self._runs.get(start.run_id)
        if existing is not None and existing.state not in TERMINAL:
            raise RunConflict("this run is already active")
        ctx = self._new_context(start)
        self._runs[start.run_id] = ctx
        self._spawn(ctx)
        return ctx.status

    async def status(self, run_id: str) -> RunStatus:
        ctx = self._runs.get(run_id)
        if ctx is not None:
            return ctx.status
        return await self._stored_status(run_id)

    async def answer(self, run_id: str, answers: dict[str, str]) -> RunStatus:
        ctx = await self._context(run_id)
        if ctx.state != WAITING_ANSWER:
            raise RunConflict("the run is not waiting for answers")
        pending = {question.id for question in ctx.questions}
        given = {qid: text.strip() for qid, text in answers.items() if qid in pending and text and text.strip()}
        if not given:
            raise ValueError("no answer matches a pending question")
        ctx.answers.update(given)
        ctx.todo.append({"type": "answers", "answers": given})
        ctx.questions = []
        return self._resume(ctx, WAITING_ANSWER)

    async def approve(self, run_id: str, approve: bool) -> RunStatus:
        ctx = await self._context(run_id)
        pending = ctx.pending
        if ctx.state != WAITING_APPROVAL or pending is None:
            raise RunConflict("the run is not waiting for an approval")
        if pending.key == BUDGET_KEY:
            ctx.budget_declined = not approve
        else:
            ctx.decisions[pending.key] = approve
        ctx.todo.append({
            "type": "decision",
            "key": pending.key,
            "approved": approve,
            "prompt": pending.prompt.model_dump(mode="json"),
            "extend": pending.extend.model_dump(mode="json") if approve and pending.extend is not None else None,
        })
        ctx.pending = None
        return self._resume(ctx, WAITING_APPROVAL)

    async def wait(self, run_id: str) -> RunStatus:
        """Wait until the run pauses or ends (tests and the replay command)."""
        task = self._tasks.get(run_id)
        if task is not None:
            await task
        return await self.status(run_id)

    def context(self, run_id: str) -> RunContext:
        return self._runs[run_id]

    # ================================================================== what handlers use

    def current_step(self) -> int | None:
        return _parent_step.get()

    async def call(
        self,
        ctx: RunContext,
        service: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        params: dict[str, Any] | None = None,
        allow_404: bool = False,
    ) -> Any:
        """Call another service with the run's timeout and retries (see `call_service`)."""
        return await self._call(ctx.run_id, service, method, path, body, params=params, allow_404=allow_404)

    async def _call(
        self,
        run_id: str,
        service: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        params: dict[str, Any] | None = None,
        allow_404: bool = False,
    ) -> Any:
        limits = self.budgets.limits
        return await call_service(
            self.tracer, self.transport, run_id=run_id, service=service, method=method, path=path,
            body=body, params=params, timeout=limits.agent_timeout_s, retries=limits.agent_retries,
            backoff=limits.retry_backoff_s, allow_404=allow_404, parent_step=_parent_step.get(),
        )

    async def llm[T: BaseModel](self, ctx: RunContext, prompt_name: str, schema: type[T], **values: str) -> T:
        """One model call with a versioned prompt file. The tool layer traces the call itself;
        the record written here keeps the parsed answer, which is what a replay returns."""
        prompt = load_prompt(prompt_name)
        async with self.tracer.step(
            ctx.run_id, AGENT, "decision", tool=f"llm:{prompt.ref}", input={"prompt": prompt.ref},
            parent_step=_parent_step.get(),
        ) as span:
            try:
                parsed = await self._llm(
                    agent=AGENT, system=prompt.system, user=prompt.render(**values), schema=schema,
                    run_id=ctx.run_id, parent_step=span.step_id,
                )
            except ServiceError as exc:
                over = budget_error(exc)
                if over is not None:
                    raise over from exc
                raise
            result = schema.model_validate(parsed.model_dump())
            span.set(output=result.model_dump(mode="json"))
        return result

    async def event(
        self, ctx: RunContext, type_: str, *, agent: str = AGENT, message: str = "", data: dict[str, Any] | None = None
    ) -> None:
        await self.tracer.event(
            ctx.run_id, RunEvent(type=type_, agent=agent, message=message[:500], data=data or {})  # type: ignore[arg-type]
        )

    async def budget(self, ctx: RunContext) -> BudgetState:
        """Read what the run has spent, keep it on the status and tell the live stream."""
        spent = BudgetState.model_validate(await self.call(ctx, "tools", "GET", f"/budget/{ctx.run_id}"))
        ctx.root.status.spend = spent
        await self.event(
            ctx, "spend", message=f"${spent.cost_usd:.4f}, {spent.tokens} tokens, {spent.pages} pages",
            data=spent.model_dump(mode="json"),
        )
        return spent

    async def step(
        self,
        ctx: RunContext,
        name: str,
        inputs: dict[str, Any],
        work: Callable[[], Awaitable[Any]],
        *,
        prefixed: bool = True,
    ) -> Any:
        """Run `work` and store its result, unless a result with the same input hash is stored already."""
        full = (ctx.prefix if prefixed else "") + name
        digest = input_hash(name, inputs, ctx.salt)
        stored = await self._find_step(ctx, full, digest)
        if stored is not None:
            ctx.root.reused.append(full)
            STEPS.labels("reused").inc()
            await self.event(
                ctx, "agent_end", agent=full, message="reused: inputs unchanged", data={"reused": True, "input_hash": digest}
            )
            return stored.output
        await self.event(ctx, "agent_start", agent=full, message=f"{full} started")
        async with self.tracer.step(
            ctx.run_id, AGENT, "decision", tool=full, input={"input_hash": digest}, parent_step=_parent_step.get()
        ) as span:
            token = _parent_step.set(span.step_id)
            pause: Exception | None = None
            output: Any = None
            try:
                output = await work()
            except (NeedsAnswer, NeedsApproval, BudgetExceeded) as exc:
                pause = exc  # a pause is a decision, not an error: it is traced as one
            finally:
                _parent_step.reset(token)
            span.set(output={"paused": type(pause).__name__, "why": str(pause)[:300]} if pause else brief(output))
        if pause is not None:
            raise pause
        await self._put_step(ctx, full, digest, output)
        STEPS.labels("run").inc()
        await self.event(ctx, "agent_end", agent=full, message=f"{full} finished", data={"reused": False})
        return output

    async def run_state(self, ctx: RunContext, state: str) -> None:
        handler = self.handlers[state]
        name = handler.name(ctx) if handler.name is not None else state
        output = await self.step(
            ctx, name, handler.inputs(self, ctx), lambda: handler.run(self, ctx), prefixed=handler.prefixed
        )
        handler.apply(ctx, output)

    async def load_idea(self, ctx: RunContext, idea_id: str) -> IdeaRecord:
        return IdeaRecord.model_validate(await self.call(ctx, "profile", "GET", f"/ideas/{idea_id}"))

    # ================================================================== the run loop

    def _new_context(self, start: RunStart) -> RunContext:
        first = INITIAL[start.kind]
        status = RunStatus(run_id=start.run_id, kind=start.kind, user_id=start.user_id, status="queued", state=first)
        return RunContext(
            start=start, status=status, state=first,
            enough=self.budgets.debate.max_survivors, max_rounds=self.budgets.debate.max_rounds,
        )

    def _spawn(self, ctx: RunContext) -> None:
        self._tasks[ctx.run_id] = asyncio.create_task(self._run(ctx), name=f"run-{ctx.run_id}")

    def _resume(self, ctx: RunContext, waited_in: str) -> RunStatus:
        ctx.state = next_state(ctx.kind, waited_in, ctx.signals())
        status = ctx.status
        status.status, status.state, status.questions, status.approval = "running", ctx.state, [], None
        self._spawn(ctx)
        return status

    async def _run(self, ctx: RunContext) -> None:
        """Body of the background task. Whatever happens, the run ends or pauses: it never hangs."""
        try:
            if not ctx.prepared:
                await self._prepare(ctx)
            await self._after_wait(ctx)
            await self._advance(ctx)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._fail(ctx, exc)

    async def _prepare(self, ctx: RunContext) -> None:
        if not ctx.reloaded:
            async with self.tracer.step(
                ctx.run_id, AGENT, "decision", tool="run_start", input=ctx.start.model_dump(mode="json")
            ):
                pass
            await self._save(ctx, create=True)
            await self._trace_status(ctx)
            await self.call(ctx, "tools", "PUT", f"/budget/{ctx.run_id}/caps", self.budgets.caps(ctx.kind))
        raw = await self.call(ctx, "profile", "GET", f"/profiles/{ctx.user_id}", allow_404=True)
        ctx.profile_found = raw is not None
        ctx.profile = StudentProfile.model_validate(raw) if raw is not None else StudentProfile(user_id=ctx.user_id)
        payload = ctx.start.payload
        if ctx.kind == "validate":
            idea_id = str(payload.get("idea_id") or "")
            if not idea_id:
                raise ValueError("a validate run needs payload.idea_id")
            title, text, version = payload.get("title"), payload.get("text"), payload.get("version")
            if not text:
                record = await self.load_idea(ctx, idea_id)
                title, text, version = title or record.title, record.text, version or record.version
            if not str(text or "").strip():
                raise ValueError("the idea has no text to validate")
            ctx.idea = IdeaInput(idea_id=idea_id, title=str(title or "Untitled idea"), text=str(text))
            ctx.base_text = ctx.idea.text
            ctx.version = max(1, int(version or 1))
        elif ctx.kind == "discover":
            ctx.wish = str(payload.get("wish") or "")
            ctx.explore = bool(payload.get("explore", True))
        ctx.prepared = True
        self._apply_answers(ctx)

    def _apply_answers(self, ctx: RunContext) -> None:
        """Append the clarifying answers to the idea text. A stated time budget also fills the profile for this run."""
        if not ctx.answers or ctx.idea is None:
            return
        ctx.idea = ctx.idea.model_copy(update={"text": with_answers(ctx.base_text, ctx.asked, ctx.answers)})
        stated = parse_hours_answer(ctx.answers.get(HOURS.id, ""))
        if stated and ctx.profile is not None:
            ctx.profile = StudentProfile.model_validate({**ctx.profile.model_dump(), **stated})

    async def _after_wait(self, ctx: RunContext) -> None:
        """Record what the user answered or decided, and extend the budget after an approval."""
        todo, ctx.todo = ctx.todo, []
        for item in todo:
            if item["type"] == "answers":
                answers: dict[str, str] = item["answers"]
                async with self.tracer.step(ctx.run_id, AGENT, "decision", tool="answer", input={"answers": answers}):
                    pass
                self._apply_answers(ctx)
                if ctx.idea is not None:
                    for qid, text in answers.items():
                        turns = [
                            {"role": "assistant", "text": ctx.asked.get(qid, qid), "question_id": qid, "run_id": ctx.run_id},
                            {"role": "user", "text": text[:4000], "question_id": qid, "run_id": ctx.run_id},
                        ]
                        for turn in turns:
                            await self._best_effort(
                                ctx, "profile", "POST", f"/conversations/{ctx.idea.idea_id}/turns", turn
                            )
            else:
                approved = bool(item["approved"])
                prompt = ApprovalPrompt.model_validate(item["prompt"])
                async with self.tracer.step(
                    ctx.run_id, AGENT, "decision", tool="approval", input={"key": item["key"], "action": prompt.action}
                ) as span:
                    span.set(output={"approved": approved, "action": prompt.action})
                APPROVALS.labels("approved" if approved else "declined").inc()
                await self._best_effort(ctx, "profile", "POST", "/approvals", {
                    "run_id": ctx.run_id, "action": prompt.action[:60],
                    "decision": "approved" if approved else "declined",
                    "estimate_cost_usd": prompt.estimate_cost_usd,
                })
                if item.get("extend"):
                    await self.call(ctx, "tools", "POST", f"/budget/{ctx.run_id}/extend", item["extend"])
        if todo:
            await self._trace_status(ctx)

    async def _advance(self, ctx: RunContext) -> None:
        while ctx.state not in TERMINAL and ctx.state not in WAITING:
            state = ctx.state
            await self._enter(ctx, state)
            try:
                if state in COSTLY:
                    await self._check_budget(ctx)
                await self.run_state(ctx, state)
            except NeedsAnswer as pause:
                ctx.questions = pause.questions
                ctx.asked.update({question.id: question.text for question in pause.questions})
            except NeedsApproval as pause:
                ctx.pending = Pending(pause.key, pause.prompt, pause.extend)
            except BudgetExceeded as over:
                if ctx.budget_declined:
                    raise RuntimeError("the budget is used up and the extension was declined") from over
                ctx.pending = self._budget_prompt(ctx, over.exceeded)
            ctx.resume_state = state
            ctx.state = next_state(ctx.kind, state, ctx.signals())
        await self._settle(ctx)

    async def _enter(self, ctx: RunContext, state: str) -> None:
        await self._save(ctx)
        await self.event(ctx, "state", message=state, data={"state": state, "kind": ctx.kind})

    async def _check_budget(self, ctx: RunContext) -> None:
        """Before a costly state: stop and ask when a counter has reached its cap."""
        spent = await self.budget(ctx)
        over = over_budget(spent)
        if over and not ctx.budget_declined:
            raise BudgetExceeded(over)

    def _budget_prompt(self, ctx: RunContext, exceeded: list[str]) -> Pending:
        more = self.budgets.caps(ctx.kind)
        what = ", ".join(exceeded) or "a limit"
        prompt = ApprovalPrompt(
            action="extend_budget",
            message=(
                f"This run has used up its budget ({what}). Continuing may cost up to ${more.cost_usd:.2f} more "
                f"({more.tokens} tokens, {more.pages} pages). Approve to continue, or decline to finish with "
                "what there is."
            ),
            estimate_cost_usd=more.cost_usd,
            estimate_pages=more.pages,
        )
        return Pending(BUDGET_KEY, prompt, more)

    async def _settle(self, ctx: RunContext) -> None:
        """The run reached a waiting state or an end state: save it, then tell the user."""
        state = ctx.state
        if state == FAILED:
            ctx.status.error = ctx.status.error or (f"input_blocked: {ctx.blocked}" if ctx.blocked else "run failed")
        elif state in (DONE, WAITING_APPROVAL):
            # At the end, and before the user is asked to approve more: the status shows what was spent so far.
            try:
                await self.budget(ctx)
            except (ServiceError, BudgetExceeded) as exc:
                log.warning("spend not read for %s: %s", ctx.run_id, exc)
        try:
            # Saved before anyone is told. A page that hears of a question, an approval prompt or a result
            # reads it from the run's status straight away, so the status has to carry it by then.
            if state in WAITING:
                await self._put_step(ctx, CONTEXT_STEP, state, ctx.snapshot())
            await self._save(ctx)
        except Exception:
            if state == FAILED:  # the failure could not be stored: the user still hears of it
                await self.event(ctx, "error", message=ctx.status.error or "run failed", data={"state": ctx.resume_state})
            raise
        if state == FAILED:
            await self.event(ctx, "error", message=ctx.status.error or "run failed", data={"state": ctx.resume_state})
        elif state == WAITING_ANSWER:
            for question in ctx.questions:
                await self.event(ctx, "question", message=question.text, data=question.model_dump(mode="json"))
        elif state == WAITING_APPROVAL and ctx.pending is not None:
            prompt = ctx.pending.prompt
            async with self.tracer.step(
                ctx.run_id, AGENT, "decision", tool="approval_request", input=prompt.model_dump(mode="json")
            ):
                pass
            await self.event(ctx, "approval_request", message=prompt.message, data=prompt.model_dump(mode="json"))
        elif state == DONE:
            async with self.tracer.step(ctx.run_id, AGENT, "decision", tool="result", input={"kind": ctx.kind}) as span:
                span.set(output=result_summary(ctx.kind, ctx.result), cache_hit=ctx.cache_hit)
            await self.event(ctx, "result", message="run finished", data=ctx.result or {})
        await self._trace_status(ctx)
        RUNS.labels(ctx.kind, ctx.status.status).inc()

    async def _fail(self, ctx: RunContext, exc: Exception) -> None:
        message = f"{type(exc).__name__}: {exc}"[:500]
        log.warning("run %s failed in %s: %s", ctx.run_id, ctx.state, message)
        ctx.resume_state = ctx.state if ctx.state not in TERMINAL else ctx.resume_state
        ctx.state = FAILED
        ctx.pending, ctx.questions = None, []
        ctx.status.error = message
        ctx.status.status, ctx.status.state = "failed", FAILED
        try:
            await self._settle(ctx)
        except Exception as second:  # the profile service may be the thing that is down
            log.warning("could not save the failure of run %s: %s", ctx.run_id, second)

    # ================================================================== storage

    async def _save(self, ctx: RunContext, create: bool = False) -> None:
        status = ctx.status
        status.state = ctx.state
        status.status = status_for(ctx.state)  # type: ignore[assignment]
        status.questions = list(ctx.questions)
        status.approval = ctx.pending.prompt if ctx.pending is not None else None
        status.result = ctx.result if ctx.state == DONE else None
        body = status.model_dump(mode="json")
        if create:
            await self.call(ctx, "profile", "POST", "/runs", body)
        else:
            await self.call(ctx, "profile", "PATCH", f"/runs/{ctx.run_id}", {name: body[name] for name in PATCH_FIELDS})

    async def _trace_status(self, ctx: RunContext) -> None:
        async with self.tracer.step(ctx.run_id, AGENT, "decision", tool="run_status", input={"kind": ctx.kind}) as span:
            span.set(output={"status": ctx.status.status, "state": ctx.state, "error": ctx.status.error})

    async def _best_effort(self, ctx: RunContext, service: str, method: str, path: str, body: Any) -> None:
        """A record that is worth keeping but not worth failing the run for."""
        try:
            await self.call(ctx, service, method, path, body)
        except (ServiceError, BudgetExceeded) as exc:
            await self.event(ctx, "info", message=f"{method} {service}{path} was not stored: {exc}")

    async def _find_step(self, ctx: RunContext, full: str, digest: str) -> StepRecord | None:
        """A stored result with this input hash: from this run, or from the run a what-if builds on."""
        for run_id in (ctx.run_id, ctx.base_run_id):
            if not run_id:
                continue
            raw = await self.call(ctx, "profile", "GET", f"/runs/{run_id}/steps/{full}", allow_404=True)
            if raw is None:
                continue
            record = StepRecord.model_validate(raw)
            unfinished = isinstance(record.output, dict) and record.output.get("complete") is False
            if record.input_hash == digest and not unfinished:
                if run_id != ctx.run_id:
                    await self._put_step(ctx, full, digest, record.output)
                return record
        return None

    async def _put_step(self, ctx: RunContext, full: str, digest: str, output: Any) -> None:
        await self.call(
            ctx, "profile", "PUT", f"/runs/{ctx.run_id}/steps/{full}", {"input_hash": digest, "output": output}
        )

    async def _stored_status(self, run_id: str) -> RunStatus:
        raw = await self._call(run_id, "profile", "GET", f"/runs/{run_id}", allow_404=True)
        if raw is None:
            raise RunNotFound(run_id)
        return RunStatus.model_validate(raw)

    async def _context(self, run_id: str) -> RunContext:
        """The run's context: from memory, or rebuilt from the stored pause after a restart."""
        ctx = self._runs.get(run_id)
        if ctx is not None:
            return ctx
        status = await self._stored_status(run_id)
        if status.state not in WAITING:
            raise RunConflict("the run is not waiting")
        raw = await self._call(run_id, "profile", "GET", f"/runs/{run_id}/steps/{CONTEXT_STEP}", allow_404=True)
        snapshot = StepRecord.model_validate(raw).output if raw is not None else None
        if not isinstance(snapshot, dict) or "start" not in snapshot:
            raise RunConflict("the run cannot be continued: its stored pause was not found")
        ctx = self._new_context(RunStart.model_validate(snapshot["start"]))
        ctx.restore(snapshot)
        ctx.status, ctx.state, ctx.questions = status, status.state, list(status.questions)
        # This process has none of the earlier results, so the run walks again from its first state.
        # Every state that already ran is skipped, because its stored input hash still matches.
        ctx.resume_state, ctx.reloaded = "", True
        self._runs[run_id] = ctx
        return ctx
