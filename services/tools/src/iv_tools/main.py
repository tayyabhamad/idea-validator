"""Tool layer service (M5): POST /fetch, POST /llm and the run budget endpoints."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from ivcommon.schemas import BudgetExtend, BudgetState, FetchRequest, FetchResponse, LLMRequest, LLMResponse
from ivcommon.service import create_app
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .budget import BudgetExceeded, Budgets
from .config import ToolsConfig, load_config
from .fetcher import Fetcher, Sleep
from .llm import LLMError, LLMNotConfigured, LLMProxy
from .metrics import BUDGET_REFUSALS


@dataclass
class Runtime:
    """Everything a request needs. Built once, replaced as a whole in tests."""

    cfg: ToolsConfig
    redis: Any
    http: httpx.AsyncClient
    tracer: Tracer
    budgets: Budgets
    fetcher: Fetcher
    llm: LLMProxy


def build_runtime(
    *,
    cfg: ToolsConfig | None = None,
    redis: Any = None,
    http: httpx.AsyncClient | None = None,
    tracer: Tracer | None = None,
    sleep: Sleep = asyncio.sleep,
) -> Runtime:
    cfg = cfg or load_config()
    if redis is None:
        import redis.asyncio as aioredis

        redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    # Redirects are not followed: a redirect could lead off the allow-list.
    http = http or httpx.AsyncClient(follow_redirects=False, max_redirects=5)
    tracer = tracer or Tracer("tools")
    budgets = Budgets(redis, cfg.budget_ttl_s)
    return Runtime(
        cfg=cfg,
        redis=redis,
        http=http,
        tracer=tracer,
        budgets=budgets,
        fetcher=Fetcher(cfg.fetch, redis, http, budgets, tracer, sleep),
        llm=LLMProxy(cfg.llm, redis, http, budgets, tracer, sleep),
    )


_runtime: Runtime | None = None


def runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = build_runtime()
    return _runtime


def set_runtime(value: Runtime | None) -> None:
    global _runtime
    _runtime = value


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    if _runtime is not None:
        await _runtime.http.aclose()
        await _runtime.redis.aclose()


async def _ready() -> bool:
    return bool(await runtime().redis.ping())


app = create_app("tools", ready=_ready, lifespan=_lifespan)


# --------------------------------------------------------------------------- errors


@app.exception_handler(BudgetExceeded)
async def _budget_exceeded(_: Request, exc: BudgetExceeded) -> JSONResponse:
    for name in exc.exceeded:
        BUDGET_REFUSALS.labels(name).inc()
    return JSONResponse({"detail": "budget_exceeded", "exceeded": exc.exceeded}, status_code=409)


@app.exception_handler(LLMError)
async def _llm_error(_: Request, exc: LLMError) -> JSONResponse:
    # 502 tells callers a retry may help; 424 means the provider refused the request itself.
    return JSONResponse(
        {"detail": "llm_upstream_error", "upstream_status": exc.status, "message": exc.message},
        status_code=502 if exc.retryable else 424,
    )


@app.exception_handler(LLMNotConfigured)
async def _llm_not_configured(_: Request, __: LLMNotConfigured) -> JSONResponse:
    return JSONResponse({"detail": "llm_not_configured"}, status_code=503)


@app.exception_handler(RedisError)
async def _redis_down(_: Request, __: RedisError) -> JSONResponse:
    return JSONResponse({"detail": "redis_unavailable"}, status_code=503)


# --------------------------------------------------------------------------- endpoints


@app.post("/fetch", response_model=FetchResponse)
async def post_fetch(request: FetchRequest) -> FetchResponse:
    return await runtime().fetcher.fetch(request)


@app.post("/llm", response_model=LLMResponse)
async def post_llm(request: LLMRequest) -> LLMResponse:
    return await runtime().llm.complete(request)


@app.get("/budget/{run_id}", response_model=BudgetState)
async def get_budget(run_id: str) -> BudgetState:
    return await runtime().budgets.state(run_id)


@app.put("/budget/{run_id}/caps", response_model=BudgetState)
async def put_caps(run_id: str, caps: BudgetExtend) -> BudgetState:
    return await runtime().budgets.set_caps(run_id, caps)


@app.post("/budget/{run_id}/extend", response_model=BudgetState)
async def post_extend(run_id: str, by: BudgetExtend) -> BudgetState:
    return await runtime().budgets.extend(run_id, by)


@app.get("/sources")
async def get_sources() -> dict[str, Any]:
    """Which hosts may be fetched and whether a token is configured for each. Never the token."""
    cfg = runtime().cfg.fetch
    return {
        "user_agent": cfg.user_agent,
        "domains": {
            host: {
                "methods": list(rule.methods),
                "auth": ("configured" if rule.token() else "missing") if rule.auth_env else "none",
                "cache_ttl_s": rule.cache_ttl_s,
            }
            for host, rule in cfg.domains.items()
        },
    }
