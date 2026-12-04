"""The Redis connection of the gateway: rate-limit counters and the run event streams."""

from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis

from ivcommon.settings import settings

_client: Any = None


def configure(client: Any) -> None:
    """Install the client every request uses. Tests pass a `fakeredis` client."""
    global _client
    _client = client


def client() -> Any:
    if _client is None:
        configure(aioredis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=3.0))
    return _client
