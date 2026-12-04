"""Chat-completions client for the hosted model (OpenRouter) and for a llama.cpp server.

This job runs on the laptop, outside the cluster, so it cannot go through the tool layer (M5).
It calls OpenRouter directly with the same request shape the tool layer uses (`iv_tools.llm`):
model and fallbacks from `config/models.yaml`, strict JSON-schema output, the response's own
cost figure when present and the price table otherwise.

The API key is read from the environment (OPENROUTER_API_KEY), is sent only in the
Authorization header, and is never printed or written to a file.
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml

from .common import PipelineError, repo_config

RETRYABLE = frozenset({408, 429, 500, 502, 503, 504})
KEY_ENV = "OPENROUTER_API_KEY"


class HostedError(RuntimeError):
    """The provider gave no usable answer after the allowed retries."""


@dataclass(frozen=True)
class Tier:
    name: str
    model: str
    fallbacks: tuple[str, ...]
    base_url: str
    prices: dict[str, tuple[float, float]] = field(default_factory=dict)  # USD per million tokens (in, out)
    temperature: bool = True  # False: requests carry no temperature (config/models.yaml says why)
    reasoning: bool = True  # False: requests ask the model not to think before answering

    def price(self, model: str) -> tuple[float, float]:
        if model in self.prices:
            return self.prices[model]
        for name, price in self.prices.items():  # a dated id of a listed model
            if model.startswith(name):
                return price
        return self.prices.get(self.model, (0.0, 0.0))


@dataclass(frozen=True)
class Reply:
    content: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_s: float


def load_models(path: str | Path | None = None) -> dict[str, Any]:
    file = repo_config("models.yaml") if path is None else Path(path)
    raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "tiers" not in raw:
        raise PipelineError(f"{file} has no tiers")
    return raw


def load_tier(name: str, models: Mapping[str, Any] | None = None) -> Tier:
    raw = models if models is not None else load_models()
    tiers = raw.get("tiers") or {}
    if name not in tiers:
        raise PipelineError(f"tier {name!r} is not in config/models.yaml (known: {', '.join(tiers)})")
    prices = {
        str(model): (float(price["in"]), float(price["out"])) for model, price in (raw.get("prices") or {}).items()
    }
    return Tier(
        name=name,
        model=str(tiers[name]["model"]),
        fallbacks=tuple(str(model) for model in tiers[name].get("fallbacks") or []),
        base_url=str(raw.get("base_url", "https://openrouter.ai/api/v1")).rstrip("/"),
        prices=prices,
        temperature=tiers[name].get("temperature", True) is not False,
        reasoning=tiers[name].get("reasoning", True) is not False,
    )


def fallback_tier_name(models: Mapping[str, Any] | None = None) -> str:
    """The tier the scorer service falls back to (`scorer.fallback_tier`)."""
    raw = models if models is not None else load_models()
    return str((raw.get("scorer") or {}).get("fallback_tier", "agent"))


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return ""


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


class ChatClient:
    """One model behind an OpenAI-compatible `/chat/completions` endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str = "",
        fallbacks: Sequence[str] = (),
        price: Callable[[str], tuple[float, float]] | None = None,
        openrouter: bool = False,
        client: httpx.Client | None = None,
        send_temperature: bool = True,
        reasoning: bool = True,
        timeout_s: float = 90.0,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.fallbacks = tuple(fallbacks)
        self._key = api_key
        self._price = price or (lambda _model: (0.0, 0.0))
        self.openrouter = openrouter
        self.send_temperature = send_temperature
        self.reasoning = reasoning
        self.client = client or httpx.Client()
        self.timeout_s = timeout_s
        self.retries = retries
        self.sleep = sleep

    @classmethod
    def for_tier(cls, tier: Tier, **kwargs: Any) -> ChatClient:
        key = os.environ.get(KEY_ENV, "").strip()
        if not key:
            raise PipelineError(f"{KEY_ENV} is not set. Set it in this shell; it is never read from a file.")
        return cls(
            tier.base_url, tier.model, api_key=key, fallbacks=tier.fallbacks, price=tier.price, openrouter=True,
            send_temperature=tier.temperature, reasoning=tier.reasoning, **kwargs,
        )

    def _scrub(self, text: str) -> str:
        return text.replace(self._key, "[redacted]") if self._key else text

    def body(
        self, messages: Sequence[Mapping[str, str]], schema: Mapping[str, Any] | None, temperature: float, max_tokens: int
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
            "max_tokens": max_tokens,
        }
        if self.send_temperature:
            body["temperature"] = temperature
        if not self.reasoning:
            body["reasoning"] = {"enabled": False}
        if self.fallbacks:
            body["models"] = [self.model, *self.fallbacks]
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "dimension_score", "strict": True, "schema": dict(schema)},
            }
            if self.openrouter:
                body["provider"] = {"require_parameters": True}  # only providers that honour response_format
        return body

    def estimate_cost(self, messages: Sequence[Mapping[str, str]], max_tokens: int) -> float:
        """Upper estimate before a call: about 4 characters per token, the whole reply budget used."""
        price_in, price_out = self._price(self.model)
        tokens_in = math.ceil(sum(len(m["content"]) for m in messages) / 4)
        return (tokens_in * price_in + max_tokens * price_out) / 1_000_000

    def _once(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        if self.openrouter:
            headers["X-Title"] = "idea-validator"
        try:
            response = self.client.post(f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=self.timeout_s)
        except httpx.TimeoutException as exc:
            raise _Failure(408, "timed out") from exc
        except httpx.HTTPError as exc:
            raise _Failure(502, f"unreachable: {type(exc).__name__}") from exc
        try:
            payload = response.json()
        except ValueError:
            payload = None
        error = payload.get("error") if isinstance(payload, dict) else None
        if response.status_code >= 400:
            message = error.get("message") if isinstance(error, dict) else response.text[:300]
            raise _Failure(response.status_code, str(message))
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not isinstance(payload, dict) or not choices or not isinstance(choices[0], dict):
            code = error.get("code") if isinstance(error, dict) else None
            raise _Failure(_int(code) or 502, str(error.get("message") if isinstance(error, dict) else "no choices"))
        return payload

    def chat(
        self,
        messages: Sequence[Mapping[str, str]],
        schema: Mapping[str, Any] | None = None,
        temperature: float = 0.1,
        max_tokens: int = 220,
    ) -> Reply:
        body = self.body(messages, schema, temperature, max_tokens)
        start = time.perf_counter()
        payload: dict[str, Any] | None = None
        for attempt in range(self.retries + 1):
            try:
                payload = self._once(body)
                break
            except _Failure as exc:
                if exc.status in RETRYABLE and attempt < self.retries:
                    self.sleep(min(10.0, 1.0 * 2**attempt))
                    continue
                raise HostedError(f"{self.model}: {exc.status} {self._scrub(exc.message)[:300]}") from None
        assert payload is not None
        latency = time.perf_counter() - start
        content = _text_of((payload["choices"][0].get("message") or {}).get("content"))
        raw_usage = payload.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        tokens_in = _int(usage.get("prompt_tokens")) or math.ceil(sum(len(m["content"]) for m in messages) / 4)
        tokens_out = _int(usage.get("completion_tokens")) or math.ceil(len(content) / 4)
        model = str(payload.get("model") or self.model)
        cost = usage.get("cost")
        if not isinstance(cost, int | float) or isinstance(cost, bool):
            price_in, price_out = self._price(model)
            cost = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
        return Reply(content, model, tokens_in, tokens_out, round(float(cost), 8), round(latency, 3))


class _Failure(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status
        self.message = message
