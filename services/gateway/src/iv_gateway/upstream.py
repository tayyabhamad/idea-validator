"""Calls to the three services behind the gateway: profile, orchestrator, agentops.

Reads may be retried once. Writes are never repeated, so a slow answer cannot create a second
user, idea or run.
"""

from __future__ import annotations

import json
from typing import Any

from ivcommon import clients
from ivcommon.clients import ServiceError
from ivcommon.settings import settings

from .config import config

# Statuses that describe the caller's own request and are passed on as they are.
PASS_THROUGH = frozenset({400, 404, 409, 422})


async def _call(
    base: str, method: str, path: str, body: Any, params: dict[str, Any] | None, timeout: float | None
) -> Any:
    return await clients.call(
        method,
        f"{base}{path}",
        json_body=body,
        params=params,
        timeout=timeout or config().upstream_timeout_s,
        retries=1 if method == "GET" else 0,
    )


async def profile(method: str, path: str, *, body: Any = None, params: dict[str, Any] | None = None) -> Any:
    return await _call(settings.profile_url, method, path, body, params, None)


async def orchestrator(method: str, path: str, *, body: Any = None, timeout: float | None = None) -> Any:
    return await _call(settings.orchestrator_url, method, path, body, None, timeout)


async def agentops(method: str, path: str, *, params: dict[str, Any] | None = None) -> Any:
    return await _call(settings.agentops_url, method, path, None, params, None)


def error_detail(exc: ServiceError) -> Any:
    """The `detail` of the service's own error body, when it sent one."""
    try:
        parsed = json.loads(exc.detail)
    except ValueError:
        return "request refused"
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    return detail if isinstance(detail, str | list) else "request refused"
