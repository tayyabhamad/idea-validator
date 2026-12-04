"""SQL for runs, run steps and approvals."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Approval, Run, RunStep


class RunRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, run_id: str) -> Run | None:
        return self.session.get(Run, run_id)

    def save(self, run: Run) -> Run:
        self.session.add(run)
        self.session.flush()
        return run

    # ------------------------------------------------------------------ steps
    def get_step(self, run_id: str, name: str) -> RunStep | None:
        return self.session.get(RunStep, (run_id, name))

    def save_step(self, step: RunStep) -> RunStep:
        self.session.add(step)
        self.session.flush()
        return step


class ApprovalRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, approval: Approval) -> Approval:
        self.session.add(approval)
        self.session.flush()
        return approval

    def list_by_run(self, run_id: str) -> Sequence[Approval]:
        query = select(Approval).where(Approval.run_id == run_id).order_by(Approval.id)
        return self.session.scalars(query).all()
