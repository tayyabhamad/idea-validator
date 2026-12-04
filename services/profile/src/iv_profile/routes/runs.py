"""Routes for run records, step results and approval decisions."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from ..deps import approval_service, run_service
from ..schemas import ApprovalIn, ApprovalOut, RunCreate, RunOut, RunPatch, StepIn, StepOut
from ..services.runs import ApprovalService, RunService

router = APIRouter(tags=["runs"])

Runs = Annotated[RunService, Depends(run_service)]
Approvals = Annotated[ApprovalService, Depends(approval_service)]
StepName = Annotated[str, Path(min_length=1, max_length=80)]


@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(body: RunCreate, service: Runs) -> RunOut:
    return service.create(body)


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, service: Runs) -> RunOut:
    return service.get(run_id)


@router.patch("/runs/{run_id}", response_model=RunOut)
def patch_run(run_id: str, body: RunPatch, service: Runs) -> RunOut:
    return service.patch(run_id, body)


@router.get("/runs/{run_id}/steps/{name}", response_model=StepOut)
def get_step(run_id: str, name: StepName, service: Runs) -> StepOut:
    return service.get_step(run_id, name)


@router.put("/runs/{run_id}/steps/{name}", response_model=StepOut)
def put_step(run_id: str, name: StepName, body: StepIn, service: Runs) -> StepOut:
    return service.put_step(run_id, name, body)


@router.post("/approvals", response_model=ApprovalOut, status_code=201)
def record_approval(body: ApprovalIn, service: Approvals) -> ApprovalOut:
    return service.record(body)


@router.get("/approvals", response_model=list[ApprovalOut])
def list_approvals(run_id: Annotated[str, Query(min_length=1)], service: Approvals) -> list[ApprovalOut]:
    return service.list_for_run(run_id)
