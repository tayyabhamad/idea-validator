"""Rules for run records, step results and approval decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ivcommon.schemas import RunStatus

from ..errors import Conflict, Invalid, NotFound
from ..models import Approval, Run, RunStep
from ..repositories.ideas import IdeaRepository
from ..repositories.runs import ApprovalRepository, RunRepository
from ..repositories.users import UserRepository
from ..schemas import ApprovalIn, ApprovalOut, RunCreate, RunOut, RunPatch, StepIn, StepOut
from .ids import new_id

STATUS_FIELDS = ("status", "state", "questions", "approval", "result", "spend", "error")


def _run_out(row: Run) -> RunOut:
    return RunOut.model_validate(
        {**row.payload, "idea_id": row.idea_id, "created_at": row.created_at, "updated_at": row.updated_at}
    )


def _step_out(row: RunStep) -> StepOut:
    return StepOut(run_id=row.run_id, name=row.name, input_hash=row.input_hash, output=row.output)


class RunService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.ideas = IdeaRepository(session)
        self.runs = RunRepository(session)

    def _run(self, run_id: str) -> Run:
        row = self.runs.get(run_id)
        if row is None:
            raise NotFound("run not found")
        return row

    def _check_idea(self, idea_id: str | None) -> None:
        if idea_id is not None and self.ideas.get(idea_id) is None:
            raise NotFound("idea not found")

    def _store(self, row: Run, status: RunStatus) -> None:
        row.status = status.status
        row.state = status.state[:60]  # the column is for filtering; the payload keeps the full value
        row.payload = status.model_dump(mode="json")
        row.updated_at = datetime.now(UTC)
        self.runs.save(row)

    def create(self, body: RunCreate) -> RunOut:
        """Create the record. Sending the same run again (same user and kind) updates it instead of failing,
        so it does not matter whether the gateway or the orchestrator writes first."""
        if not body.user_id:
            raise Invalid("user_id is required")
        run_id = body.run_id or new_id("run")
        existing = self.runs.get(run_id)
        if existing is not None:
            if existing.user_id != body.user_id or existing.kind != body.kind:
                raise Conflict("run id already used by another run")
            return self.patch(run_id, RunPatch.model_validate(body.model_dump(exclude_unset=True)))
        if self.users.get(body.user_id) is None:
            raise NotFound("user not found")
        self._check_idea(body.idea_id)
        status = RunStatus.model_validate({**body.model_dump(), "run_id": run_id})
        row = Run(id=run_id, user_id=body.user_id, kind=body.kind, idea_id=body.idea_id,
                  status=status.status, state=status.state[:60], payload=status.model_dump(mode="json"))
        try:
            self.runs.save(row)
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise Conflict("run already exists") from exc
        return _run_out(row)

    def get(self, run_id: str) -> RunOut:
        return _run_out(self._run(run_id))

    def patch(self, run_id: str, body: RunPatch) -> RunOut:
        """Change only the fields that were sent. The result must still be a valid `RunStatus`."""
        row = self._run(run_id)
        sent = body.model_fields_set
        changes: dict[str, Any] = {
            name: value for name, value in body.model_dump(mode="json").items() if name in sent and name in STATUS_FIELDS
        }
        for required in ("status", "state"):  # these two are never null
            if changes.get(required, "") is None:
                del changes[required]
        if "idea_id" in sent and body.idea_id is not None:
            self._check_idea(body.idea_id)
            row.idea_id = body.idea_id
        self._store(row, RunStatus.model_validate({**row.payload, **changes}))
        self.session.commit()
        return _run_out(row)

    # ------------------------------------------------------------------ steps
    def get_step(self, run_id: str, name: str) -> StepOut:
        row = self.runs.get_step(run_id, name)
        if row is None:
            raise NotFound("step not found")
        return _step_out(row)

    def put_step(self, run_id: str, name: str, body: StepIn) -> StepOut:
        """Store a step's output with the hash of its inputs. A re-run compares hashes and skips the step when equal."""
        self._run(run_id)
        row = self.runs.get_step(run_id, name)
        if row is None:
            row = RunStep(run_id=run_id, name=name, input_hash=body.input_hash, output=body.output)
        else:
            row.input_hash = body.input_hash
            row.output = body.output
        self.runs.save_step(row)
        self.session.commit()
        return _step_out(row)


class ApprovalService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.runs = RunRepository(session)
        self.approvals = ApprovalRepository(session)

    def _require_run(self, run_id: str) -> None:
        if self.runs.get(run_id) is None:
            raise NotFound("run not found")

    def record(self, body: ApprovalIn) -> ApprovalOut:
        self._require_run(body.run_id)
        row = self.approvals.add(Approval(
            run_id=body.run_id, action=body.action, decision=body.decision, estimate_cost_usd=body.estimate_cost_usd,
        ))
        self.session.commit()
        return _approval_out(row)

    def list_for_run(self, run_id: str) -> list[ApprovalOut]:
        self._require_run(run_id)
        return [_approval_out(row) for row in self.approvals.list_by_run(run_id)]


def _approval_out(row: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=row.id, run_id=row.run_id, action=row.action, decision=row.decision,  # type: ignore[arg-type]
        estimate_cost_usd=row.estimate_cost_usd, decided_at=row.decided_at,
    )
