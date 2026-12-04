"""Profile, Session and Cache service (M2).

Postgres for users, profiles, ideas, versions, verdicts and runs. Redis for the cache.
Migrations run at start-up (set RUN_MIGRATIONS=0 when an init container runs `alembic upgrade head`).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ivcommon.service import create_app

from . import db, kv
from .errors import DomainError
from .routes import router

MIGRATION_ATTEMPTS = 10  # 3 seconds apart: long enough for Postgres to come up, short enough to fail visibly


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if os.getenv("RUN_MIGRATIONS", "1") != "0":
        await run_in_threadpool(db.run_migrations, None, MIGRATION_ATTEMPTS)
    yield
    db.dispose()


def _check() -> bool:
    return db.ping() and kv.ping()


async def _ready() -> bool:
    """Ready means both stores answer: Postgres and Redis."""
    return await run_in_threadpool(_check)


app = create_app("profile", ready=_ready, lifespan=lifespan)
app.include_router(router)


@app.exception_handler(DomainError)
async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)
