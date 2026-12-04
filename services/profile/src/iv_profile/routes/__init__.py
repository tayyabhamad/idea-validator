"""HTTP layer: parse the request, call one service method, return its result. Nothing else."""

from __future__ import annotations

from fastapi import APIRouter

from . import cache, ideas, runs, users

router = APIRouter()
router.include_router(users.router)
router.include_router(ideas.router)
router.include_router(runs.router)
router.include_router(cache.router)
