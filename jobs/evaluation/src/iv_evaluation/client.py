"""The public API of the gateway, as a user's browser would call it (architecture, section 4)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx

from .config import EvalError

RETRY_STATUS = frozenset({502, 503, 504})
MAX_RATE_WAITS = 8


class GatewayError(EvalError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class Gateway:
    def __init__(
        self,
        base_url: str,
        client: httpx.AsyncClient | None = None,
        *,
        timeout_s: float = 30.0,
        retries: int = 2,
        max_rate_wait_s: float = 65.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient()
        self.timeout_s = timeout_s
        self.retries = retries
        self.max_rate_wait_s = max_rate_wait_s
        self.sleep = sleep

    async def close(self) -> None:
        await self.client.aclose()

    async def request(self, method: str, path: str, token: str | None = None, body: Any = None) -> Any:
        """One call. A rate limit (429) is waited out as the gateway asks; a gateway or upstream
        outage (502, 503, 504, no connection) is retried a few times."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        attempt = waits = 0
        while True:
            try:
                response = await self.client.request(
                    method, f"{self.base_url}{path}", json=body, headers=headers, timeout=self.timeout_s
                )
            except httpx.HTTPError as exc:
                if attempt < self.retries:
                    attempt += 1
                    await self.sleep(0.5 * 2**attempt)
                    continue
                raise GatewayError(599, f"{method} {path}: {type(exc).__name__}") from exc
            if response.status_code == 429 and waits < MAX_RATE_WAITS:
                waits += 1
                await self.sleep(min(self.max_rate_wait_s, _retry_after(response)))
                continue
            if response.status_code in RETRY_STATUS and attempt < self.retries:
                attempt += 1
                await self.sleep(0.5 * 2**attempt)
                continue
            if response.status_code >= 400:
                raise GatewayError(response.status_code, f"{method} {path}: {_detail(response)}")
            try:
                return response.json()
            except ValueError as exc:
                raise GatewayError(response.status_code, f"{method} {path}: the answer is not JSON") from exc

    async def register(self, email: str, password: str) -> str:
        """Create a user and return its token. An address that exists already is signed in instead."""
        credentials = {"email": email, "password": password}
        try:
            answer = await self.request("POST", "/auth/register", body=credentials)
        except GatewayError as exc:
            if exc.status != 409:
                raise
            answer = await self.request("POST", "/auth/login", body=credentials)
        return str(answer["token"])

    async def put_profile(self, token: str, profile: Mapping[str, Any]) -> dict[str, Any]:
        fields = {key: value for key, value in profile.items() if key not in ("user_id", "version")}
        return dict(await self.request("PUT", "/profile", token, fields))

    async def validate(self, token: str, title: str, text: str) -> dict[str, Any]:
        return dict(await self.request("POST", "/validate", token, {"title": title, "text": text}))

    async def run_status(self, token: str, run_id: str) -> dict[str, Any]:
        return dict(await self.request("GET", f"/runs/{run_id}", token))

    async def answer(self, token: str, run_id: str, answers: Mapping[str, str]) -> dict[str, Any]:
        return dict(await self.request("POST", f"/runs/{run_id}/answer", token, {"answers": dict(answers)}))

    async def approve(self, token: str, run_id: str, approve: bool) -> dict[str, Any]:
        return dict(await self.request("POST", f"/runs/{run_id}/approve", token, {"approve": approve}))

    async def trace(self, token: str, run_id: str) -> list[dict[str, Any]]:
        records = await self.request("GET", f"/runs/{run_id}/trace", token)
        return [record for record in records if isinstance(record, dict)] if isinstance(records, list) else []


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(1.0, float(response.headers.get("Retry-After", "5")))
    except ValueError:
        return 5.0


def _detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:300]
    detail = payload.get("detail") if isinstance(payload, dict) else payload
    return str(detail)[:300]
