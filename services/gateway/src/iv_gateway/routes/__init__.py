"""The public API (architecture section 4)."""

from __future__ import annotations

from fastapi import APIRouter

from . import auth, ideas, runs

router = APIRouter()
router.include_router(auth.router)
router.include_router(runs.router)
router.include_router(ideas.router)
