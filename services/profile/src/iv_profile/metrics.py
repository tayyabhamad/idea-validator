"""Prometheus metrics of the profile service."""

from __future__ import annotations

from prometheus_client import Counter

# result: hit, miss, or error (Redis could not be read, served as a miss)
CACHE_REQUESTS = Counter("iv_cache_requests_total", "Cache lookups by result", ["result"])
