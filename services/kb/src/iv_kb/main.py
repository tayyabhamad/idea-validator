"""Knowledge Base service (M6): search, card lookup, raw-item intake, ingestion, stats.

The handlers are thin: the work is synchronous code in `iv_kb.kb` and runs in a worker thread,
so embedding and reranking never block the event loop (and the health probes).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from prometheus_client import Counter
from pydantic import Field

from ivcommon.schemas import (
    CardLookupRequest,
    CardLookupResponse,
    IdeaCard,
    IngestionRun,
    Model,
    RawItem,
    SearchRequest,
    SearchResponse,
)
from ivcommon.service import create_app
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .interfaces import KBStatsFull
from .kb import VERSION_KEY, KnowledgeBase

log = logging.getLogger("iv_kb")

SEARCH_CACHE = Counter("iv_kb_search_cache_total", "Search requests by cache result", ["result"])
INGESTED = Counter("iv_kb_ingested_items_total", "Raw items processed by ingestion", ["outcome"])


class RawBatch(Model):
    items: list[RawItem] = Field(max_length=5000)


class IngestRequest(Model):
    limit: int | None = Field(default=None, ge=1, le=5000)


class NicheAssignments(Model):
    assignments: dict[str, str]


class Runtime:
    """What the handlers need: the knowledge base, Redis (cache and index version) and the tracer."""

    def __init__(self, kb: KnowledgeBase | None = None, redis: Any = None, tracer: Tracer | None = None) -> None:
        self._kb = kb
        self._redis = redis
        self.tracer = tracer or Tracer("kb")
        self.ingest_lock = asyncio.Lock()
        self.inflight: dict[str, asyncio.Task[SearchResponse]] = {}  # searches running now, by cache key

    @property
    def kb(self) -> KnowledgeBase:
        if self._kb is None:
            self._kb = KnowledgeBase.from_settings()
        return self._kb

    def redis(self) -> Any:
        if self._redis is None and settings.redis_url:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(
                settings.redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2
            )
        return self._redis

    # ------------------------------------------------------------------ index version and cache
    async def index_version(self) -> str:
        """Empty when Redis cannot be reached: then nothing is cached."""
        try:
            return str(await self.redis().get(VERSION_KEY) or "0")
        except Exception as exc:
            log.warning("index version unavailable: %s", exc)
            return ""

    async def bump_version(self) -> None:
        """Called after every change to the index, so cached results are never served stale."""
        try:
            await self.redis().incr(VERSION_KEY)
        except Exception as exc:
            log.warning("index version not bumped: %s", exc)

    async def cache_get(self, key: str) -> SearchResponse | None:
        try:
            cached = await self.redis().get(key)
            return SearchResponse.model_validate_json(cached) if cached else None
        except Exception as exc:
            log.warning("search cache read failed: %s", exc)
            return None

    async def cache_put(self, key: str, response: SearchResponse) -> None:
        try:
            await self.redis().set(key, response.model_dump_json(), ex=self.kb.config.cache_ttl_s)
        except Exception as exc:
            log.warning("search cache write failed: %s", exc)

    async def ready(self) -> bool:
        return await asyncio.to_thread(self.kb.ready)

    async def work(self, function: Callable[..., Any], *args: Any) -> Any:
        """Run blocking knowledge-base code in a worker thread. A back end that is down becomes a 503."""
        try:
            return await asyncio.to_thread(function, *args)
        except Exception as exc:
            if not backend_down(exc):
                raise
            log.warning("backend unavailable in %s: %s", getattr(function, "__name__", "call"), exc)
            raise HTTPException(status_code=503, detail=f"backend unavailable: {type(exc).__name__}") from exc


def backend_down(exc: Exception) -> bool:
    """Postgres, Qdrant or the network failed, as opposed to a bug in this service."""
    if isinstance(exc, OSError | TimeoutError):
        return True
    package = type(exc).__module__.split(".")[0]
    names = {cls.__name__ for cls in type(exc).__mro__}
    if package == "psycopg":
        return bool(names & {"OperationalError", "InterfaceError"})
    return package in ("qdrant_client", "httpx", "httpcore", "grpc")


def cache_key(version: str, request: SearchRequest) -> str:
    body = request.model_dump(mode="json", exclude={"run_id"})
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:32]
    return f"kb:search:v{version}:{digest}"


def build_app(runtime: Runtime | None = None) -> FastAPI:
    rt = runtime or Runtime()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:  # best effort: /ready keeps trying until Postgres and Qdrant are up
            await asyncio.to_thread(rt.kb.start)
        except Exception as exc:
            log.warning("kb not ready at start-up: %s", exc)
        yield

    app = create_app("kb", ready=rt.ready, lifespan=lifespan)
    app.state.runtime = rt

    async def cached_search(request: SearchRequest) -> SearchResponse:
        version = await rt.index_version()
        key = cache_key(version, request) if version else ""
        cached = await rt.cache_get(key) if key else None
        if cached is not None:
            SEARCH_CACHE.labels("hit").inc()
            cached.cache_hit = True
            return cached
        # The same search asked again while the first is still running joins it instead of queueing a
        # second one: the agents of one run ask overlapping questions at the same moment, and a caller
        # that timed out asks again. Searches run one model call at a time (iv_kb/embed.py), so every
        # duplicate would make all the others wait longer.
        flight = cache_key(version or "-", request)
        task = rt.inflight.get(flight)
        if task is None:
            SEARCH_CACHE.labels("miss").inc()

            async def compute() -> SearchResponse:
                response: SearchResponse = await rt.work(rt.kb.search, request)
                if key:
                    await rt.cache_put(key, response)
                return response

            def finished(done: asyncio.Task[SearchResponse]) -> None:
                rt.inflight.pop(flight, None)
                if not done.cancelled():
                    done.exception()  # read here, so a failure nobody waited for is not logged as lost

            task = asyncio.create_task(compute())
            rt.inflight[flight] = task
            task.add_done_callback(finished)
        else:
            SEARCH_CACHE.labels("joined").inc()
        # Shielded: a caller that gives up must not stop the search for the others, or for its own retry.
        return await asyncio.shield(task)

    @app.post("/search", response_model=SearchResponse)
    async def post_search(request: SearchRequest) -> SearchResponse:
        if not request.run_id:
            return await cached_search(request)
        trace_input = {"query": request.query, "top_k": request.top_k, "rerank": request.rerank,
                       "filters": request.filters.model_dump(mode="json", exclude_none=True)}
        async with rt.tracer.step(request.run_id, "kb", "tool_call", tool="search_kb", input=trace_input) as span:
            response = await cached_search(request)
            span.set(
                cache_hit=response.cache_hit,
                output={"evidence_ids": [item.evidence_id for item in response.items],
                        "n_cards": response.n_cards, "n_platforms": response.n_platforms},
            )
            return response

    @app.post("/cards/lookup", response_model=CardLookupResponse)
    async def post_lookup(request: CardLookupRequest) -> CardLookupResponse:
        return await rt.work(rt.kb.lookup, request.ids)

    @app.get("/cards/vectors")
    async def get_vectors(offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=2000)) -> dict[str, Any]:
        return await rt.work(rt.kb.vectors, offset, limit)

    @app.put("/cards/niches")
    async def put_niches(request: NicheAssignments) -> dict[str, int]:
        updated = await rt.work(rt.kb.set_niches, request.assignments)
        if updated:
            await rt.bump_version()
        return {"updated": updated}

    @app.get("/cards/{card_id}", response_model=IdeaCard)
    async def get_card(card_id: str) -> IdeaCard:
        card = await rt.work(rt.kb.card, card_id)
        if card is None:
            raise HTTPException(status_code=404, detail="card not found")
        return card

    @app.get("/cards")
    async def get_cards(
        offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=1000), kind: str | None = None
    ) -> dict[str, Any]:
        return await rt.work(rt.kb.cards, offset, limit, kind)

    @app.post("/raw")
    async def post_raw(batch: RawBatch) -> dict[str, int]:
        accepted, queued = await rt.work(rt.kb.add_raw, batch.items)
        return {"accepted": accepted, "queued": queued}

    @app.post("/ingest/run", response_model=IngestionRun)
    async def post_ingest(request: IngestRequest | None = None) -> IngestionRun:
        async with rt.ingest_lock:  # one run at a time: two would process the same pending items
            run = await rt.work(rt.kb.ingest, request.limit if request else None)
        for outcome in ("added", "merged", "dropped"):
            INGESTED.labels(outcome).inc(getattr(run, outcome))
        if run.added or run.merged:
            await rt.bump_version()
        return run

    @app.get("/stats", response_model=KBStatsFull)
    async def get_stats() -> KBStatsFull:
        stats: KBStatsFull = await rt.work(rt.kb.stats)
        stats.index_version = await rt.index_version()
        return stats

    return app


app = build_app()
