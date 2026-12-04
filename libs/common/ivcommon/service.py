"""App factory shared by every service: /health, /ready, /metrics and request metrics."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

ReadyCheck = Callable[[], Awaitable[bool]]

HTTP_REQUESTS = Counter(
    "iv_http_requests_total", "HTTP requests", ["service", "path", "method", "status"]
)
HTTP_LATENCY = Histogram(
    "iv_http_request_seconds", "HTTP request latency in seconds", ["service", "path"]
)


def setup_logging() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
    )


def create_app(
    name: str,
    ready: ReadyCheck | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[Any]] | None = None,
) -> FastAPI:
    """Build a FastAPI app with the endpoints every module must expose.

    /health says the process is alive. /ready says it can serve now (for example the
    database is reachable), which is what the Kubernetes readiness probe calls.
    """
    setup_logging()
    app = FastAPI(title=f"idea-validator {name}", version=os.getenv("IMAGE_TAG", "dev"), lifespan=lifespan)

    @app.middleware("http")
    async def _metrics(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", "unmatched")
            if path not in ("/health", "/ready", "/metrics"):
                HTTP_REQUESTS.labels(name, path, request.method, str(status)).inc()
                HTTP_LATENCY.labels(name, path).observe(time.perf_counter() - start)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": name}

    @app.get("/ready", include_in_schema=False)
    async def readiness() -> Response:
        ok = True
        if ready is not None:
            try:
                ok = bool(await ready())
            except Exception:  # a failing dependency means "not ready", never a crash
                ok = False
        return JSONResponse({"ready": ok, "service": name}, status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
