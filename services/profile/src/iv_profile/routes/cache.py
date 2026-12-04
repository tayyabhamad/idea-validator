"""Routes for the Redis cache. A hit or a miss is reported in the body and counted in the metrics."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query

from ..deps import cache_service
from ..schemas import CacheEntry, CacheStored, VerdictKeyIn, VerdictKeyOut
from ..services.cache import MAX_TTL_S, CacheService

router = APIRouter(tags=["cache"])

Cache = Annotated[CacheService, Depends(cache_service)]


@router.post("/cache/verdict-key", response_model=VerdictKeyOut)
def verdict_key(body: VerdictKeyIn, service: Cache) -> VerdictKeyOut:
    return VerdictKeyOut(key=service.verdict_key(body))


@router.get("/cache/{key:path}", response_model=CacheEntry)
def get_cached(key: str, service: Cache) -> CacheEntry:
    return service.get(key)


@router.put("/cache/{key:path}", response_model=CacheStored)
def put_cached(
    key: str,
    value: Annotated[Any, Body()],
    service: Cache,
    ttl: Annotated[int | None, Query(ge=1, le=MAX_TTL_S)] = None,
) -> CacheStored:
    return service.put(key, value, ttl)
