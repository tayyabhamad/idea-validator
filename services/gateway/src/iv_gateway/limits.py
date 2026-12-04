"""Rate limits: fixed windows counted in Redis.

One counter per bucket, subject and window: `rl:<bucket>:<user|ip>:<id>:<window number>`. The
counter expires with its window, so nothing has to be cleaned up.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Any

from redis.exceptions import RedisError
from starlette.requests import Request

log = logging.getLogger("iv_gateway.limits")


class RateLimited(Exception):
    def __init__(self, bucket: str, subject: str, retry_after: int) -> None:
        super().__init__(f"rate limit exceeded for {bucket} per {subject}")
        self.bucket = bucket
        self.subject = subject
        self.retry_after = retry_after


async def enforce(
    redis: Any, bucket: str, subject: str, subject_id: str, limit: int, window_seconds: int, now: float | None = None
) -> None:
    """Count this request. Raise RateLimited when the subject is over `limit` in the current window."""
    moment = time.time() if now is None else now
    window = int(moment // window_seconds)
    key = f"rl:{bucket}:{subject}:{subject_id}:{window}"
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds + 1)
        count = int((await pipe.execute())[0])
    except RedisError as exc:
        # Redis being down already makes the gateway not ready. Refusing every request here would add nothing.
        log.warning("rate limit not counted: %s", type(exc).__name__)
        return
    if count > limit:
        retry_after = max(1, math.ceil((window + 1) * window_seconds - moment))
        raise RateLimited(bucket, subject, retry_after)


def client_ip(request: Request, trusted_proxy_hops: int) -> str:
    """The address the limit is counted against.

    Behind the ingress the socket address is the ingress itself, so the client is taken from
    X-Forwarded-For, counted from the right: only entries added by our own proxies are trusted.
    """
    if trusted_proxy_hops > 0:
        forwarded = [part.strip() for part in ",".join(request.headers.getlist("x-forwarded-for")).split(",")]
        forwarded = [part for part in forwarded if part]
        if len(forwarded) >= trusted_proxy_hops:
            return forwarded[-trusted_proxy_hops][:64]
    return request.client.host if request.client else "unknown"
