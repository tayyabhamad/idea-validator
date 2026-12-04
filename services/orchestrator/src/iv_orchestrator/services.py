"""The one door for outgoing calls: `call_service`.

Every call to another service goes through this function. It applies the timeout and the
bounded retries, and it writes one `tool_call` trace record holding the request path and the
response body. The replay command reads those records back and answers from them instead of
calling the services, which is why nothing in the orchestrator may call a service any other way.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any, Protocol

from pydantic import BaseModel

from ivcommon import clients
from ivcommon.clients import ServiceError
from ivcommon.settings import settings
from ivcommon.trace import Tracer

AGENT = "orchestrator"
TOOL_PREFIX = "svc"
RETRY_STATUS = frozenset({502, 503, 504, 599})


class BudgetExceeded(RuntimeError):
    """A service refused a call because the run's budget is used up (HTTP 409 from the tool layer)."""

    def __init__(self, exceeded: list[str]) -> None:
        super().__init__("budget_exceeded: " + (", ".join(exceeded) or "limit reached"))
        self.exceeded = exceeded


class Transport(Protocol):
    async def send(
        self, service: str, method: str, path: str, *, body: Any, params: dict[str, Any] | None, timeout: float
    ) -> Any: ...


class HttpTransport:
    """Real calls, through `ivcommon.clients`. Retries are done by `call_service`, so none here."""

    async def send(
        self, service: str, method: str, path: str, *, body: Any, params: dict[str, Any] | None, timeout: float
    ) -> Any:
        return await clients.call(
            method, base_url(service) + path, json_body=body, params=params, timeout=timeout, retries=0
        )


def base_url(service: str) -> str:
    url = getattr(settings, f"{service}_url", "")
    if not url:
        raise ValueError(f"unknown service {service!r}")
    return str(url)


def tool_name(service: str, method: str, path: str) -> str:
    return f"{TOOL_PREFIX}:{service}:{method}:{path}"


def _without_parent_step(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_parent_step(v) for k, v in value.items() if k != "parent_step"}
    if isinstance(value, list):
        return [_without_parent_step(v) for v in value]
    return value


def request_key(body: Any, params: dict[str, Any] | None) -> str:
    """Hash of a request, used to match a replayed call with its recording.

    `parent_step` is left out: step ids are handed out afresh in a replay.
    """
    canonical = json.dumps(
        {"body": _without_parent_step(body), "params": params or {}}, sort_keys=True, default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def budget_error(error: ServiceError) -> BudgetExceeded | None:
    """A budget refusal, whether it comes straight from the tool layer or wrapped by an agent."""
    if "budget_exceeded" not in error.detail:
        return None
    exceeded: list[str] = []
    try:
        parsed = json.loads(error.detail)
        if isinstance(parsed, dict) and isinstance(parsed.get("exceeded"), list):
            exceeded = [str(name) for name in parsed["exceeded"]]
    except ValueError:
        pass
    return BudgetExceeded(exceeded)


async def call_service(
    tracer: Tracer,
    transport: Transport,
    *,
    run_id: str,
    service: str,
    method: str,
    path: str,
    body: Any = None,
    params: dict[str, Any] | None = None,
    timeout: float = 30.0,
    retries: int = 2,
    backoff: float = 0.3,
    allow_404: bool = False,
    parent_step: int | None = None,
) -> Any:
    """One traced call to another service. Returns the response body, or None for an allowed 404.

    Raises `BudgetExceeded` when the run's budget is used up and `ServiceError` for any other
    failure that is left after the retries.
    """
    payload = body.model_dump(mode="json") if isinstance(body, BaseModel) else body
    recorded_input = {
        "service": service, "method": method, "path": path, "params": params, "body": payload,
        "key": request_key(payload, params),
    }
    async with tracer.step(
        run_id, AGENT, "tool_call", tool=tool_name(service, method, path), input=recorded_input, parent_step=parent_step
    ) as span:
        attempt = 0
        while True:
            try:
                # The outer timeout stops a call even if the transport's own timeout does not fire.
                async with asyncio.timeout(timeout + 1.0):
                    data = await transport.send(service, method, path, body=payload, params=params, timeout=timeout)
                span.set(output={"status": 200, "body": data}, retries=attempt)
                return data
            except TimeoutError:
                error = ServiceError(599, f"{method} {service}{path} timed out after {timeout:g}s")
            except ServiceError as exc:
                error = exc
            if error.status == 404 and allow_404:
                span.set(output={"status": 404, "body": None}, retries=attempt)
                return None
            if error.status in RETRY_STATUS and attempt < retries and "budget_exceeded" not in error.detail:
                attempt += 1
                await asyncio.sleep(backoff * (2 ** (attempt - 1)))
                continue
            span.set(output={"status": error.status, "detail": error.detail}, retries=attempt)
            over = budget_error(error)
            if over is not None:
                raise over from error
            raise error
