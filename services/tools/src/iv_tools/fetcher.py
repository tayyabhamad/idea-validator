"""POST /fetch: the only way any module reads the web.

Order of checks: allow-list, cache, robots.txt, run budget, per-domain rate limit, then the
request itself with a size cap, a timeout and a bounded back-off. The response is sanitised
before it is cached or returned. A refusal is a normal answer: `blocked: true` and a reason.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from ivcommon.schemas import FetchRequest, FetchResponse
from ivcommon.trace import Tracer

from .budget import Budgets
from .config import DomainRule, FetchConfig
from .metrics import BLOCKED_INJECTIONS, FETCHES
from .sanitiser import sanitise_json, sanitise_text

log = logging.getLogger("iv_tools.fetch")

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_ROBOTS_MAX_CHARS = 500_000
_ROBOTS_LOCAL_TTL_S = 600.0  # a parsed robots.txt is kept in this process at most this long, then re-read from Redis

Sleep = Callable[[float], Awaitable[None]]


class _Refused(Exception):
    def __init__(self, reason: str, status: int = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


class Robots:
    """robots.txt per host. The body is cached in Redis, the parsed form in this process."""

    def __init__(self, cfg: FetchConfig, redis: Any, http: httpx.AsyncClient) -> None:
        self.cfg = cfg
        self.redis = redis
        self.http = http
        self._parsers: dict[str, tuple[float, RobotFileParser]] = {}

    async def allowed(self, host: str, url: str) -> bool:
        parser = await self._parser(host)
        return parser.can_fetch(self.cfg.user_agent, url)

    async def _parser(self, host: str) -> RobotFileParser:
        now = time.monotonic()
        cached = self._parsers.get(host)
        if cached and cached[0] > now:
            return cached[1]
        key = f"robots:{host}"
        stored = await self.redis.get(key)
        if stored:
            record = json.loads(stored)
            state, body = str(record.get("state", "unreachable")), str(record.get("body", ""))
        else:
            state, body = await self._download(host)
            ttl = self.cfg.robots_error_ttl_s if state == "unreachable" else self.cfg.robots_ttl_s
            await self.redis.set(key, json.dumps({"state": state, "body": body}), ex=max(1, ttl))
            log.info("robots.txt for %s: %s", host, state)
        parser = RobotFileParser()
        if state == "ok":
            parser.parse(body.splitlines())
        elif state == "missing":
            parser.parse([])  # no robots.txt (any 4xx) means nothing is disallowed (RFC 9309)
        else:
            parser.parse(["User-agent: *", "Disallow: /"])  # unreachable (5xx, 429, network error): assume disallowed
        local_ttl = min(_ROBOTS_LOCAL_TTL_S, float(self.cfg.robots_error_ttl_s)) if state == "unreachable" else _ROBOTS_LOCAL_TTL_S
        self._parsers[host] = (now + local_ttl, parser)
        return parser

    async def _download(self, host: str) -> tuple[str, str]:
        try:
            response = await self.http.get(
                f"https://{host}/robots.txt",
                headers={"User-Agent": self.cfg.user_agent, "Accept": "text/plain"},
                timeout=httpx.Timeout(self.cfg.timeout_s, connect=self.cfg.connect_timeout_s),
                follow_redirects=True,
            )
        except httpx.HTTPError:
            return "unreachable", ""
        if 200 <= response.status_code < 300:
            return "ok", response.text[:_ROBOTS_MAX_CHARS]
        if response.status_code == 429 or response.status_code >= 500:
            return "unreachable", ""
        return "missing", ""


def _content_kind(content_type: str, body: bytes) -> str:
    kind = content_type.split(";")[0].strip().lower()
    if "json" in kind:
        return "json"
    if "html" in kind or "xml" in kind:
        return "html"
    if kind.startswith("text/"):
        return "text"
    if not kind:
        return "json" if body.lstrip()[:1] in (b"{", b"[") else "text"
    return "other"


class Fetcher:
    def __init__(
        self,
        cfg: FetchConfig,
        redis: Any,
        http: httpx.AsyncClient,
        budgets: Budgets,
        tracer: Tracer,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self.cfg = cfg
        self.redis = redis
        self.http = http
        self.budgets = budgets
        self.tracer = tracer
        self.sleep = sleep
        self.clock: Callable[[], float] = time.time  # wall clock for rate-limit windows
        self.robots = Robots(cfg, redis, http)

    # ------------------------------------------------------------------ checks
    def rule_for(self, url: str, method: str) -> DomainRule | None:
        """The allow-list entry for this URL, or None. Only https on the default port is accepted."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
            return None
        rule = self.cfg.domains.get((parts.hostname or "").lower())
        if rule is None or method not in rule.methods:
            return None
        return rule

    async def _rate_ok(self, rule: DomainRule) -> bool:
        """Fixed window per domain in Redis, shared by every replica."""
        rate = rule.active_rate()
        window = int(self.clock() / rate.per_s)
        key = f"rl:{rule.host}:{window}"
        count = int(await self.redis.incr(key))
        if count == 1:
            await self.redis.expire(key, max(1, math.ceil(rate.per_s * 2)))
        return count <= rate.requests

    def _cache_key(self, request: FetchRequest) -> str:
        body = json.dumps(request.body, sort_keys=True, default=str) if request.body is not None else ""
        digest = hashlib.sha256(f"{request.method}\n{request.url}\n{body}".encode()).hexdigest()
        return f"fetch:{self.cfg.version}:{digest}"

    def _refuse(self, request: FetchRequest, reason: str, domain: str, status: int = 0) -> FetchResponse:
        FETCHES.labels(domain, reason).inc()
        return FetchResponse(url=request.url, status=status, blocked=True, reason=reason, fetched_at=datetime.now(UTC))

    # ------------------------------------------------------------------ main path
    async def fetch(self, request: FetchRequest) -> FetchResponse:
        rule = self.rule_for(request.url, request.method)
        if rule is None:
            return self._refuse(request, "domain_not_allowed", "other")
        host = rule.host
        key = self._cache_key(request)
        cacheable = rule.cache_ttl_s > 0
        if cacheable and request.use_cache:
            stored = await self.redis.get(key)
            if stored:
                FETCHES.labels(host, "cache_hit").inc()
                hit = FetchResponse.model_validate_json(stored)
                hit.cache_hit = True
                return hit
        if not await self.robots.allowed(host, request.url):
            return self._refuse(request, "robots_disallow", host)

        # Only a request that goes out to the network counts as a page. Raises BudgetExceeded (HTTP 409).
        await self.budgets.reserve(request.run_id, "pages")
        try:
            if not await self._rate_ok(rule):
                raise _Refused("rate_limited")
            status, content_type, body = await self._download(request, rule)
            if _content_kind(content_type, body) == "other":
                raise _Refused("unsupported_content_type", status)
        except _Refused as refusal:
            await self.budgets.release(request.run_id, "pages")
            return self._refuse(request, refusal.reason, host, refusal.status)
        except BaseException:
            await self.budgets.release(request.run_id, "pages")
            raise

        response = await self._clean(request, status, content_type, body)
        FETCHES.labels(host, "ok" if status < 400 else "http_error").inc()
        if cacheable and status == 200:
            await self.redis.set(key, response.model_dump_json(), ex=rule.cache_ttl_s)
        return response

    # ------------------------------------------------------------------ network
    def _headers(self, rule: DomainRule) -> dict[str, str]:
        headers = {"User-Agent": self.cfg.user_agent, "Accept": "application/json, text/html;q=0.9, text/plain;q=0.8"}
        headers.update(rule.headers)
        token = rule.token()
        if token:  # the key stays inside this module: never logged, cached or returned
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _once(self, request: FetchRequest, rule: DomainRule, cap: int) -> tuple[int, httpx.Headers, bytes]:
        timeout = httpx.Timeout(self.cfg.timeout_s, connect=self.cfg.connect_timeout_s)
        extra: dict[str, Any] = {"json": request.body} if request.method == "POST" else {}
        async with (
            asyncio.timeout(self.cfg.timeout_s),
            self.http.stream(request.method, request.url, headers=self._headers(rule), timeout=timeout, **extra) as response,
        ):
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > cap:
                raise _Refused("too_large", response.status_code)
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > cap:
                    raise _Refused("too_large", response.status_code)
                chunks.append(chunk)
            return response.status_code, response.headers, b"".join(chunks)

    def _wait(self, attempt: int, headers: httpx.Headers) -> float | None:
        """Seconds to wait before the next attempt, or None when the server asks for more than we allow."""
        asked: float | None = None
        retry_after = headers.get("retry-after", "").strip()
        remaining = headers.get("x-ratelimit-remaining", headers.get("x-rate-limit-remaining", "")).strip()
        reset = headers.get("x-ratelimit-reset", headers.get("x-rate-limit-reset", "")).strip()
        if retry_after.isdigit():
            asked = float(retry_after)
        elif remaining == "0" and reset.isdigit():
            # GitHub gives the reset as epoch seconds, Product Hunt as seconds from now.
            asked = max(0.0, float(reset) - self.clock()) if float(reset) > 1e9 else float(reset)
        if asked is not None and asked > self.cfg.backoff_max_s:
            return None
        wait = asked if asked is not None else min(self.cfg.backoff_max_s, self.cfg.backoff_base_s * (2**attempt))
        return wait * (1 + random.uniform(0, 0.3))

    async def _download(self, request: FetchRequest, rule: DomainRule) -> tuple[int, str, bytes]:
        cap = min(request.max_bytes, self.cfg.max_bytes)
        for attempt in range(self.cfg.retries + 1):
            try:
                status, headers, body = await self._once(request, rule, cap)
            except (TimeoutError, httpx.TimeoutException) as exc:
                raise _Refused("timeout") from exc
            except httpx.HTTPError as exc:
                log.warning("fetch failed for %s: %s", rule.host, type(exc).__name__)
                raise _Refused("upstream_error") from exc
            limited = status == 429 or (
                status == 403 and ("retry-after" in headers or headers.get("x-ratelimit-remaining", "") == "0")
            )
            if not limited and status not in RETRY_STATUS:
                return status, headers.get("content-type", ""), body
            wait = self._wait(attempt, headers) if attempt < self.cfg.retries else None
            if wait is None:
                if limited:
                    raise _Refused("rate_limited", status)
                return status, headers.get("content-type", ""), body  # a 5xx is passed through with its status
            log.info("back-off %.1fs after HTTP %s from %s", wait, status, rule.host)
            await self.sleep(wait)
        raise _Refused("upstream_error")  # pragma: no cover

    # ------------------------------------------------------------------ sanitising
    async def _clean(self, request: FetchRequest, status: int, content_type: str, body: bytes) -> FetchResponse:
        text = body.decode("utf-8", errors="replace")
        kind = _content_kind(content_type, body)
        data: Any = None
        parsed: Any = None
        removed: dict[str, int]
        if kind == "json":
            try:
                parsed = json.loads(text)
            except ValueError:
                kind = "text"
        if kind == "json":
            data, removed = sanitise_json(parsed, max_chars=self.cfg.max_text_chars)
            text = ""
        else:
            cleaned = sanitise_text(text, html=(kind == "html"), max_chars=self.cfg.max_text_chars)
            text, removed = cleaned.text, cleaned.removed
        flags = list(removed)
        if removed:
            for rule_name, count in removed.items():
                BLOCKED_INJECTIONS.labels(rule_name).inc(count)
            # The trace names the rules and the source, never the removed text.
            async with self.tracer.step(
                request.run_id, request.agent, "decision", tool="sanitiser", input={"url": request.url}
            ) as span:
                span.set(output={"action": "stripped", "flags": flags, "removed": removed})
        return FetchResponse(
            url=request.url,
            status=status,
            content_type=content_type,
            text=text,
            data=data,
            flags=flags,
            fetched_at=datetime.now(UTC),
        )
