"""Tracing and live events.

Every agent step, tool call and model call writes one TraceRecord under its run id (Guide 2.3).
A record goes to three places, all best-effort so tracing can never break a request:
  1. stdout as a JSON line,
  2. the AgenticOps service (POST /trace),
  3. the run's live event stream in Redis (`events:<run_id>`), which the gateway relays as SSE.
"""

from __future__ import annotations

import itertools
import json
import logging
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx

from .schemas import RunEvent, TraceRecord
from .settings import settings

log = logging.getLogger("ivcommon.trace")
_local_counter = itertools.count(1)
MAX_FIELD_CHARS = 4000


def _clip(value: Any) -> Any:
    """Keep trace payloads small. Long strings are cut; other values pass through."""
    if isinstance(value, str) and len(value) > MAX_FIELD_CHARS:
        return value[:MAX_FIELD_CHARS] + "...[cut]"
    return value


class Span:
    """Mutable holder for one step while it runs. Fill in the fields, the tracer emits it."""

    def __init__(self, record: TraceRecord) -> None:
        self.record = record

    @property
    def step_id(self) -> int:
        return self.record.step_id

    def set(self, **fields: Any) -> None:
        for key, value in fields.items():
            setattr(self.record, key, value)


class Tracer:
    def __init__(self, service: str) -> None:
        self.service = service
        self._http: httpx.AsyncClient | None = None
        self._redis: Any = None

    # ------------------------------------------------------------------ plumbing
    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=3.0)
        return self._http

    def _redis_client(self) -> Any:
        if self._redis is None and settings.redis_url:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        return self._redis

    async def next_step(self, run_id: str) -> int:
        """Step ids count up per run. Redis keeps the counter so all services share it."""
        redis = self._redis_client()
        if redis is not None and run_id:
            try:
                return int(await redis.incr(f"steps:{run_id}"))
            except Exception as exc:  # fall back to a local counter
                log.debug("step counter fallback: %s", exc)
        return next(_local_counter)

    # ------------------------------------------------------------------ output
    async def event(self, run_id: str, event: RunEvent) -> None:
        redis = self._redis_client()
        if redis is None or not run_id:
            return
        event.ts = event.ts or datetime.now(UTC)
        try:
            key = f"events:{run_id}"
            await redis.xadd(key, {"data": event.model_dump_json()}, maxlen=5000, approximate=True)
            await redis.expire(key, 86400)
        except Exception as exc:
            log.debug("event not delivered: %s", exc)

    async def emit(self, record: TraceRecord) -> None:
        record.ts = record.ts or datetime.now(UTC)
        record.input = _clip(record.input)
        record.output = _clip(record.output)
        line = record.model_dump_json()
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        if settings.agentops_url:
            try:
                await self._client().post(
                    f"{settings.agentops_url}/trace",
                    content=line,
                    headers={"content-type": "application/json"},
                )
            except Exception as exc:
                log.debug("trace not delivered: %s", exc)
        await self.event(
            record.run_id,
            RunEvent(
                type=record.kind if record.kind != "decision" else "info",
                agent=record.agent,
                message=record.tool or record.kind,
                data={
                    "step_id": record.step_id,
                    "tool": record.tool,
                    "model": record.model,
                    "tokens_in": record.tokens_in,
                    "tokens_out": record.tokens_out,
                    "cost_usd": record.cost_usd,
                    "latency_ms": record.latency_ms,
                    "cache_hit": record.cache_hit,
                    "error": record.error,
                },
            ),
        )

    @asynccontextmanager
    async def step(
        self,
        run_id: str,
        agent: str,
        kind: str = "decision",
        *,
        tool: str | None = None,
        input: Any = None,
        parent_step: int | None = None,
    ) -> AsyncIterator[Span]:
        """Time one step and emit its record on exit, including when it raises."""
        record = TraceRecord(
            run_id=run_id,
            step_id=await self.next_step(run_id),
            parent_step=parent_step,
            agent=agent,
            kind=kind,  # type: ignore[arg-type]
            tool=tool,
            input=input if isinstance(input, str | int | float | bool | type(None)) else json.loads(json.dumps(input, default=str)),
        )
        span = Span(record)
        start = time.perf_counter()
        try:
            yield span
        except Exception as exc:
            record.error = f"{type(exc).__name__}: {exc}"[:500]
            raise
        finally:
            record.latency_ms = int((time.perf_counter() - start) * 1000)
            await self.emit(record)
