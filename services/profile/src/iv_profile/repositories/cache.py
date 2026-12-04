"""Redis storage for the cache. Values are stored as JSON text under a `cache:` prefix."""

from __future__ import annotations

from typing import Any

PREFIX = "cache:"


class CacheRepository:
    def __init__(self, redis: Any) -> None:
        self.redis = redis

    def get(self, key: str) -> str | None:
        value = self.redis.get(PREFIX + key)
        return None if value is None else str(value)

    def set(self, key: str, value: str, ttl: int) -> None:
        self.redis.set(PREFIX + key, value, ex=ttl)
