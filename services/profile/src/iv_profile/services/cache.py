"""Rules for the cache: versioned keys, counted hits and misses.

A verdict cache key holds everything that can change the answer (architecture rule 7): the idea
text hash, the user, the profile version, the rubrics version, the weights version and the engine
version. Change any of them and the old entry is simply never asked for again.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

import yaml
from redis.exceptions import RedisError

from ivcommon.settings import settings

from ..errors import Invalid, Unavailable
from ..metrics import CACHE_REQUESTS
from ..repositories.cache import CacheRepository
from ..schemas import CacheEntry, CacheStored, VerdictKeyIn
from .users import ProfileService

log = logging.getLogger("iv_profile.cache")

DEFAULT_TTL_S = 24 * 3600
MAX_TTL_S = 30 * 24 * 3600


def idea_text_hash(idea_text: str) -> str:
    """Hash of the text with runs of whitespace collapsed, so re-pasting an idea still hits."""
    return hashlib.sha256(" ".join(idea_text.split()).encode("utf-8")).hexdigest()[:32]


def verdict_cache_key(
    idea_text: str,
    user_id: str,
    profile_version: int,
    rubrics_version: str,
    weights_version: str,
    engine_version: str,
) -> str:
    return (
        f"verdict:{idea_text_hash(idea_text)}:{user_id}:p{profile_version}"
        f":{rubrics_version}:{weights_version}:{engine_version}"
    )


def engine_versions() -> dict[str, str]:
    """`weights_version` and `engine_version` from `verdict.yaml` (mounted ConfigMap, else the repository file)."""
    candidates = [Path(os.getenv("CONFIG_DIR", settings.config_dir)) / "verdict.yaml"]
    candidates += [parent / "config" / "verdict.yaml" for parent in Path(__file__).resolve().parents]
    for path in candidates:
        if path.exists():
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            return {name: str(raw[name]) for name in ("weights_version", "engine_version") if name in raw}
    return {}


class CacheService:
    def __init__(self, cache: CacheRepository, profiles: ProfileService) -> None:
        self.cache = cache
        self.profiles = profiles

    def get(self, key: str) -> CacheEntry:
        """A cache that cannot be read is a miss, counted as `error`: the caller computes the value again."""
        try:
            raw = self.cache.get(key)
        except RedisError as exc:
            log.warning("cache read failed: %s", type(exc).__name__)
            CACHE_REQUESTS.labels("error").inc()
            return CacheEntry(key=key, hit=False, value=None)
        if raw is None:
            CACHE_REQUESTS.labels("miss").inc()
            return CacheEntry(key=key, hit=False, value=None)
        CACHE_REQUESTS.labels("hit").inc()
        return CacheEntry(key=key, hit=True, value=json.loads(raw))

    def put(self, key: str, value: Any, ttl: int | None = None) -> CacheStored:
        seconds = DEFAULT_TTL_S if ttl is None else ttl
        try:
            self.cache.set(key, json.dumps(value, separators=(",", ":")), seconds)
        except RedisError as exc:
            log.warning("cache write failed: %s", type(exc).__name__)
            raise Unavailable("cache is unavailable") from exc
        return CacheStored(key=key, ttl=seconds)

    def verdict_key(self, body: VerdictKeyIn) -> str:
        """Build the key, filling in any version the caller left out from the place that owns it."""
        profile_version = body.profile_version
        if profile_version is None:
            profile_version = self.profiles.current_version(body.user_id)
        weights_version, engine_version = body.weights_version, body.engine_version
        if weights_version is None or engine_version is None:
            known = engine_versions()
            weights_version = weights_version or known.get("weights_version")
            engine_version = engine_version or known.get("engine_version")
        if not weights_version or not engine_version:
            raise Invalid("weights_version and engine_version are required: verdict.yaml is not readable here")
        return verdict_cache_key(
            body.idea_text, body.user_id, profile_version,
            body.rubrics_version or settings.rubrics_version, weights_version, engine_version,
        )
