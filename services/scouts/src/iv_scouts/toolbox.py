"""The scouts' only way out: POST tools/fetch. Each call is traced as a `tool_call`."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from ivcommon import clients
from ivcommon.clients import ServiceError
from ivcommon.schemas import FetchRequest, FetchResponse
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import ScoutsConfig

Sleep = Callable[[float], Awaitable[None]]

# Refusals that will be the same for every later request of the run, so the source stops.
_FATAL_REASONS = frozenset({"domain_not_allowed", "robots_disallow", "budget_exceeded"})


class SourceError(Exception):
    """One request (or, when `fatal`, the whole source) could not be completed."""

    def __init__(self, reason: str, fatal: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.fatal = fatal


class ToolClient:
    def __init__(self, cfg: ScoutsConfig, tracer: Tracer, sleep: Sleep = asyncio.sleep) -> None:
        self.cfg = cfg
        self.tracer = tracer
        self.sleep = sleep

    async def fetch(
        self,
        source: str,
        url: str,
        *,
        run_id: str = "",
        method: str = "GET",
        body: Any = None,
        max_bytes: int = 800_000,
        ok: tuple[int, ...] = (200,),
        parent_step: int | None = None,
    ) -> FetchResponse:
        """One fetch through the tool layer. Raises SourceError for anything but a usable answer."""
        agent = f"scout.{source}"
        request = FetchRequest(url=url, method=method, body=body, run_id=run_id, agent=agent, max_bytes=max_bytes)  # type: ignore[arg-type]
        response: FetchResponse | None = None
        failure = ""
        for attempt in range(self.cfg.rate_limit_retries + 1):
            async with self.tracer.step(
                run_id, agent, "tool_call", tool="fetch", input={"method": method, "url": url}, parent_step=parent_step
            ) as span:
                try:
                    raw = await clients.post(
                        f"{settings.tools_url}/fetch", request,
                        timeout=self.cfg.tools_timeout_s, retries=self.cfg.tools_retries,
                    )
                except ServiceError as exc:
                    if exc.status == 409:  # the run budget is used up: no later request can succeed either
                        raise SourceError("budget_exceeded", fatal=True) from exc
                    raise SourceError("tool_timeout" if exc.status == 599 else f"tool_error_{exc.status}") from exc
                response = FetchResponse.model_validate(raw)
                failure = ""
                if response.blocked:
                    failure = response.reason or "blocked"
                elif response.status not in ok:
                    failure = f"http_{response.status}"
                span.set(
                    cache_hit=response.cache_hit,
                    retries=attempt,
                    error=failure or None,
                    output={"status": response.status, "blocked": response.blocked, "reason": response.reason,
                            "cache_hit": response.cache_hit, "flags": response.flags},
                )
            if failure != "rate_limited" or attempt >= self.cfg.rate_limit_retries:
                break
            await self.sleep(self.cfg.rate_limit_wait_s)  # the tool layer keeps the per-domain limit: wait for a slot
        if response is None or failure:
            raise SourceError(failure or "no_response", fatal=failure in _FATAL_REASONS)
        return response

    async def token_configured(self, host: str) -> bool:
        """Ask the tool layer whether it holds a token for this host. The token itself never leaves it."""
        try:
            raw = await clients.get(f"{settings.tools_url}/sources", timeout=10.0, retries=self.cfg.tools_retries)
        except ServiceError:
            return False
        domains = raw.get("domains") if isinstance(raw, dict) else None
        entry = domains.get(host) if isinstance(domains, dict) else None
        return isinstance(entry, dict) and entry.get("auth") == "configured"
