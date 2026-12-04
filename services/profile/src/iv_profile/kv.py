"""The Redis connection used by the cache layer."""

from __future__ import annotations

from typing import Any

import redis

from ivcommon.settings import settings

_client: Any = None


def configure(client: Any) -> None:
    """Install the client every request uses. Tests pass a `fakeredis` client."""
    global _client
    _client = client


def client() -> Any:
    if _client is None:
        configure(redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=3.0))
    return _client


def ping() -> bool:
    return bool(client().ping())
