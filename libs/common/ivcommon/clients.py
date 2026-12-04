"""HTTP helpers for calls between services: timeouts, bounded retries, and the LLM helper.

All hosted-model calls go through the tool layer (M5), because the NetworkPolicy lets only
M5 reach the internet. `llm_json` is the one function agents use to talk to a model.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .schemas import ChatMessage, LLMRequest, LLMResponse
from .settings import settings

T = TypeVar("T", bound=BaseModel)

RETRY_STATUS = {502, 503, 504}


class ServiceError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class LLMOutputError(RuntimeError):
    """The model's output failed schema validation after the allowed retry."""


class ReplayMiss(RuntimeError):
    """Replay mode is on and no recorded response exists for this prompt."""


_shared: httpx.AsyncClient | None = None


def http() -> httpx.AsyncClient:
    global _shared
    if _shared is None:
        _shared = httpx.AsyncClient()
    return _shared


async def call(
    method: str,
    url: str,
    *,
    json_body: Any = None,
    params: dict[str, Any] | None = None,
    timeout: float = 30.0,
    retries: int = 2,
    headers: dict[str, str] | None = None,
) -> Any:
    """One JSON request with a timeout and a bounded number of retries.

    Retries happen only on connection errors, timeouts and 502/503/504. Everything else
    raises ServiceError straight away so a bad request is never repeated.
    """
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = await http().request(
                method, url, json=json_body, params=params, timeout=timeout, headers=headers
            )
            if response.status_code in RETRY_STATUS and attempt < retries:
                last = ServiceError(response.status_code, response.text[:300])
            elif response.status_code >= 400:
                raise ServiceError(response.status_code, response.text[:500])
            else:
                return response.json() if response.content else None
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = exc
            if attempt >= retries:
                break
        await asyncio.sleep(0.3 * (2**attempt))
    raise ServiceError(599, f"{method} {url} failed after {retries + 1} attempts: {last}")


async def post(url: str, body: Any = None, **kwargs: Any) -> Any:
    payload = body.model_dump(mode="json") if isinstance(body, BaseModel) else body
    return await call("POST", url, json_body=payload, **kwargs)


async def get(url: str, **kwargs: Any) -> Any:
    return await call("GET", url, **kwargs)


# --------------------------------------------------------------------------- model calls


def _prompt_key(agent: str, system: str, user: str) -> str:
    return hashlib.sha256(f"{agent}\n{system}\n{user}".encode()).hexdigest()[:20]


def _replay_path(root: str, agent: str, key: str) -> Path:
    return Path(root) / agent / f"{key}.json"


async def llm_json[T: BaseModel](
    *,
    agent: str,
    system: str,
    user: str,
    schema: type[T],
    run_id: str = "",
    tier: str = "agent",
    parent_step: int | None = None,
    max_tokens: int = 900,
    temperature: float = 0.2,
) -> tuple[T, LLMResponse]:
    """Ask a hosted model for JSON matching `schema`, through the tool layer.

    The output is validated here. One retry is allowed, with the validation error added to
    the prompt. After that the call fails with LLMOutputError and the caller decides what
    to do (abstain, fall back, or stop).

    Behaviour tests set LLM_REPLAY_DIR to replay recorded responses, so agent logic is
    tested without a model. LLM_RECORD_DIR records responses for later replay.
    """
    key = _prompt_key(agent, system, user)
    replay_dir = os.getenv("LLM_REPLAY_DIR", "")
    if replay_dir:
        path = _replay_path(replay_dir, agent, key)
        if not path.exists():
            raise ReplayMiss(f"no recorded response for agent={agent} key={key}")
        recorded = LLMResponse.model_validate_json(path.read_text(encoding="utf-8"))
        return _parse(recorded, schema), recorded

    messages = [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]
    error = ""
    for attempt in range(2):
        if error:
            messages = [
                *messages[:2],
                ChatMessage(role="user", content=f"Your last reply was rejected: {error}. Reply with valid JSON only."),
            ]
        request = LLMRequest(
            run_id=run_id,
            agent=agent,
            tier=tier,  # type: ignore[arg-type]
            messages=messages,
            json_schema=schema.model_json_schema(),
            schema_name=schema.__name__,
            temperature=temperature,
            max_tokens=max_tokens,
            parent_step=parent_step,
        )
        raw = await post(f"{settings.tools_url}/llm", request, timeout=90.0, retries=1)
        response = LLMResponse.model_validate(raw)
        try:
            parsed = _parse(response, schema)
        except (ValidationError, ValueError) as exc:
            error = str(exc)[:400]
            if attempt == 1:
                raise LLMOutputError(f"{agent}: invalid output after retry: {error}") from exc
            continue
        record_dir = os.getenv("LLM_RECORD_DIR", "")
        if record_dir:
            path = _replay_path(record_dir, agent, key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(response.model_dump_json(indent=2), encoding="utf-8")
        return parsed, response
    raise LLMOutputError(f"{agent}: no valid output")  # pragma: no cover


def _parse[T: BaseModel](response: LLMResponse, schema: type[T]) -> T:
    data = response.data
    if data is None:
        text = response.content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            text = text[text.find("{") :] if "{" in text else text
        data = json.loads(text)
    return schema.model_validate(data)
