"""Niche and Trend Analyst service (M7).

POST /recompute, GET /niches, GET /niches/{id}/series, POST /niches/match, GET /gaps.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from ivcommon.clients import ServiceError
from ivcommon.schemas import Gap, Niche, NichePoint
from ivcommon.service import create_app
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import AnalystConfig, load_config
from .repository import Repository, SqlRepository
from .service import NicheMatchRequest, NoCardsError, match_niches, recompute

log = logging.getLogger("iv_analyst")
tracer = Tracer("analyst")


class State:
    repo: Repository | None = None
    config: AnalystConfig | None = None
    storage_ready: bool = False


state = State()
_recompute_lock = asyncio.Lock()  # one recompute at a time


def config() -> AnalystConfig:
    """Read once from the ConfigMap file. A changed ConfigMap needs a rollout."""
    if state.config is None:
        state.config = load_config()
    return state.config


def use_repository(repo: Repository | None) -> None:
    """Swap the storage (tests and local runs use MemoryRepository)."""
    state.repo = repo
    state.storage_ready = False


async def repository() -> Repository:
    if state.repo is None:
        state.repo = SqlRepository.from_url(settings.database_url)
    if not state.storage_ready:
        await state.repo.init()  # creates schema `analyst` and its tables if missing
        state.storage_ready = True
    return state.repo


async def _ready() -> bool:
    config()
    return await (await repository()).ping()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        await repository()
    except Exception as exc:  # the database may start after this pod: /ready retries
        log.warning("storage not ready at start-up: %s", type(exc).__name__)
    yield


app = create_app("analyst", ready=_ready, lifespan=lifespan)


@app.exception_handler(ServiceError)
async def _upstream_failed(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": f"upstream call failed: {exc}"[:400]}, status_code=502)


@app.exception_handler(SQLAlchemyError)
async def _storage_failed(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    state.storage_ready = False
    return JSONResponse({"detail": f"storage unavailable: {type(exc).__name__}"}, status_code=503)


@app.post("/recompute")
async def post_recompute(run_id: str = "") -> dict[str, int]:
    repo = await repository()
    async with _recompute_lock:
        try:
            return await recompute(repo, config(), tracer, run_id or f"analyst-{uuid.uuid4().hex[:8]}")
        except NoCardsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/niches", response_model=list[Niche])
async def get_niches() -> list[Niche]:
    return await (await repository()).list_niches()


@app.get("/niches/{niche_id}/series", response_model=list[NichePoint])
async def get_series(niche_id: str) -> list[NichePoint]:
    repo = await repository()
    if await repo.get_niche(niche_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown niche {niche_id}")
    return await repo.get_series(niche_id)


@app.post("/niches/match", response_model=list[Niche])
async def post_match(request: NicheMatchRequest) -> list[Niche]:
    return await match_niches(await repository(), config(), tracer, request)


@app.get("/gaps", response_model=list[Gap])
async def get_gaps(niche_ids: str = "", limit: int = Query(default=20, ge=1, le=200)) -> list[Gap]:
    wanted = [niche_id.strip() for niche_id in niche_ids.split(",") if niche_id.strip()]
    return await (await repository()).list_gaps(wanted or None, limit)
