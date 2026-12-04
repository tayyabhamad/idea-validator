"""API Gateway (M1): the only entrance to the system.

Login (bearer JWT), rate limits, input validation, CORS, and the live event stream. Everything
else is forwarded to profile, the orchestrator or agentops.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ivcommon.clients import ServiceError
from ivcommon.service import create_app

from . import store, upstream
from .auth import AuthNotConfigured, secret
from .config import config
from .limits import RateLimited
from .metrics import RATE_LIMITED
from .routes import router

log = logging.getLogger("iv_gateway")

DOCS_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})


def cors_origins() -> list[str]:
    """Origins allowed to call the API from a browser: CORS_ORIGINS, comma separated. Empty means none."""
    return [origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()]


async def _ready() -> bool:
    """Ready means: the rules file is readable, the signing secret is set, and Redis answers."""
    config()
    secret()
    return bool(await store.client().ping())


async def _rate_limited(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RateLimited)
    RATE_LIMITED.labels(exc.bucket, exc.subject).inc()
    return JSONResponse(
        {"detail": "too many requests", "retry_after": exc.retry_after},
        status_code=429,
        headers={"Retry-After": str(exc.retry_after)},
    )


async def _upstream_failed(_: Request, exc: Exception) -> JSONResponse:
    """A refusal that is about the caller's request is passed on. Anything else is a bad gateway."""
    assert isinstance(exc, ServiceError)
    if exc.status in upstream.PASS_THROUGH:
        return JSONResponse({"detail": upstream.error_detail(exc)}, status_code=exc.status)
    log.error("a service behind the gateway failed with status %s", exc.status)
    return JSONResponse({"detail": "a service behind the gateway is unavailable"}, status_code=502)


async def _auth_not_configured(_: Request, exc: Exception) -> JSONResponse:
    log.error("JWT_SECRET is not set")
    return JSONResponse({"detail": "sign-in is not configured"}, status_code=503)


def build_app() -> FastAPI:
    app = create_app("gateway", ready=_ready)
    if os.getenv("EXPOSE_DOCS", "") != "1":
        # This is the public entrance: without a token only register, login, health, ready and metrics answer.
        app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", None) not in DOCS_PATHS]
    app.include_router(router)
    app.add_exception_handler(RateLimited, _rate_limited)
    app.add_exception_handler(ServiceError, _upstream_failed)
    app.add_exception_handler(AuthNotConfigured, _auth_not_configured)
    origins = cors_origins()
    if origins:
        # Added last, so it is the outermost layer: error replies carry the CORS headers too.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "PUT", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
            expose_headers=["Retry-After"],
            max_age=600,
        )
    return app


app = build_app()
