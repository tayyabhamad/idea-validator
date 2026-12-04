"""POST /llm: the proxy to OpenRouter chat completions (docs/research/03-rag-agents.md, section 4).

The API key is read from the environment for each call and only ever placed in the
Authorization header of the outgoing request. It is not logged, cached, traced or returned.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import math
import random
import time
from typing import Any

import httpx

from ivcommon.schemas import LLMRequest, LLMResponse
from ivcommon.trace import Tracer

from .budget import Budgets
from .config import LLMConfig, Tier
from .fetcher import Sleep
from .metrics import LLM_CALLS, LLM_COST, LLM_FALLBACKS, LLM_TOKENS

log = logging.getLogger("iv_tools.llm")

RETRYABLE = frozenset({408, 429, 500, 502, 503, 504})
_TRACE_CHARS = 2000
_DROP_FOR_STRICT = frozenset({
    "default", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "pattern", "format", "minItems", "maxItems", "uniqueItems",
})
_NAME_MAPS = frozenset({"properties", "$defs", "definitions"})


class LLMError(Exception):
    """The provider did not give a usable answer. `status` is the provider's code."""

    def __init__(self, status: int, message: str, wait: float | None = None) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status
        self.message = message
        self.wait = wait  # seconds the provider asked us to wait (Retry-After)

    @property
    def retryable(self) -> bool:
        return self.status in RETRYABLE


class LLMNotConfigured(Exception):
    """No API key in the environment."""


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Shape a JSON schema for `strict: true`: closed objects with every property required.

    Pydantic leaves fields with defaults optional and objects open, and adds range and length
    keywords that strict structured outputs reject on some providers. Those are removed here;
    the caller still validates the answer against the full model (ivcommon.clients.llm_json).
    Free-form maps (`additionalProperties` already set) are left alone.
    """

    def walk(node: Any, names: bool = False) -> Any:
        if isinstance(node, list):
            return [walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        if names:  # a map from property or definition name to its schema: keep every key
            return {key: walk(value) for key, value in node.items()}
        out = {
            key: walk(value, names=key in _NAME_MAPS) for key, value in node.items() if key not in _DROP_FOR_STRICT
        }
        if isinstance(out.get("properties"), dict):
            out["required"] = list(out["properties"])
            out.setdefault("additionalProperties", False)
        return out

    result = walk(copy.deepcopy(schema))
    return result if isinstance(result, dict) else schema


def is_fallback(model: str, tier: Tier) -> bool:
    """True when the answering model is not the first choice.

    OpenRouter may answer with a dated id of the requested model; that is not a fallback.
    """
    if model == tier.model:
        return False
    if any(model == name or model.startswith(name) for name in tier.fallbacks):
        return True
    return not model.startswith(tier.model)


def _text_of(content: Any) -> str:
    """Message content is a string, or a list of parts for some providers."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return ""


def _parse_json(content: str) -> Any:
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text[:4].lower() == "json":
            text = text[4:]
    try:
        return json.loads(text)
    except ValueError:
        return None  # the caller validates and retries (ivcommon.clients.llm_json)


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


class LLMProxy:
    def __init__(
        self,
        cfg: LLMConfig,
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

    # ------------------------------------------------------------------ request
    def tier(self, name: str) -> Tier:
        return self.cfg.tiers[name]

    def body(self, request: LLMRequest) -> dict[str, Any]:
        tier = self.tier(request.tier)
        body: dict[str, Any] = {
            "model": tier.model,
            "messages": [message.model_dump() for message in request.messages],
            "max_tokens": request.max_tokens,
        }
        if tier.temperature:
            body["temperature"] = request.temperature
        if not tier.reasoning:
            body["reasoning"] = {"enabled": False}
        if tier.fallbacks:
            body["models"] = tier.models  # tried in this order when the one before fails
        if request.json_schema is not None:
            schema = strict_schema(request.json_schema) if self.cfg.strict_schema else request.json_schema
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": request.schema_name, "strict": self.cfg.strict_schema, "schema": schema},
            }
            # Route only to providers that honour response_format.
            body["provider"] = {"require_parameters": True}
        return body

    def _scrub(self, text: str) -> str:
        key = self.cfg.api_key()
        return text.replace(key, "[redacted]") if key else text

    def _estimate(self, request: LLMRequest, body: dict[str, Any]) -> tuple[int, float]:
        """Upper estimate of tokens and cost before the call: about 4 characters per token."""
        chars = sum(len(message.content) for message in request.messages)
        chars += len(json.dumps(body.get("response_format", ""))) if request.json_schema is not None else 0
        tokens_in = math.ceil(chars / 4)
        price_in, price_out = self.cfg.price(self.tier(request.tier).model)
        cost = (tokens_in * price_in + request.max_tokens * price_out) / 1_000_000
        return tokens_in + request.max_tokens, cost

    # ------------------------------------------------------------------ provider call
    async def _once(self, body: dict[str, Any], key: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "X-Title": self.cfg.title}
        try:
            response = await self.http.post(
                f"{self.cfg.base_url}/chat/completions", json=body, headers=headers, timeout=self.cfg.timeout_s
            )
        except httpx.TimeoutException as exc:
            raise LLMError(408, "provider timed out") from exc
        except httpx.HTTPError as exc:
            raise LLMError(502, f"provider unreachable: {type(exc).__name__}") from exc
        try:
            payload = response.json()
        except ValueError:
            payload = None
        error = payload.get("error") if isinstance(payload, dict) else None
        if response.status_code >= 400:
            message = error.get("message") if isinstance(error, dict) else response.text[:300]
            retry_after = response.headers.get("retry-after", "").strip()
            raise LLMError(response.status_code, str(message), float(retry_after) if retry_after.isdigit() else None)
        if not isinstance(payload, dict):
            raise LLMError(502, "provider returned a body that is not JSON")
        choices = payload.get("choices") or []
        if error and not choices:  # a failure during generation can arrive with HTTP 200
            code = error.get("code") if isinstance(error, dict) else None
            message = error.get("message") if isinstance(error, dict) else error
            raise LLMError(_int(code) or 502, str(message))
        if not choices or not isinstance(choices[0], dict):
            raise LLMError(502, "provider returned no choices")
        choice_error = choices[0].get("error")
        if choice_error or choices[0].get("finish_reason") == "error":
            code = choice_error.get("code") if isinstance(choice_error, dict) else None
            message = choice_error.get("message") if isinstance(choice_error, dict) else "generation failed"
            raise LLMError(_int(code) or 502, str(message))
        return payload

    async def _call(self, body: dict[str, Any], key: str) -> tuple[dict[str, Any], int]:
        """One call with a bounded back-off. Returns the payload and the number of retries used."""
        for attempt in range(self.cfg.retries + 1):
            try:
                return await self._once(body, key), attempt
            except LLMError as exc:
                if not exc.retryable or attempt >= self.cfg.retries:
                    raise
                if exc.wait is not None and exc.wait > self.cfg.backoff_max_s:
                    raise
                wait = exc.wait if exc.wait is not None else self.cfg.backoff_base_s * (2**attempt)
                log.info("model call back-off %.1fs after provider status %s", wait, exc.status)
                await self.sleep(min(wait, self.cfg.backoff_max_s) * (1 + random.uniform(0, 0.3)))
        raise LLMError(502, "no attempt was made")  # pragma: no cover

    def _response(self, request: LLMRequest, payload: dict[str, Any], latency_ms: int) -> LLMResponse:
        tier = self.tier(request.tier)
        message = payload["choices"][0].get("message") or {}
        content = _text_of(message.get("content"))
        raw_usage = payload.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        tokens_in = _int(usage.get("prompt_tokens")) or math.ceil(sum(len(m.content) for m in request.messages) / 4)
        tokens_out = _int(usage.get("completion_tokens")) or math.ceil(len(content) / 4)
        model = str(payload.get("model") or tier.model)
        cost = usage.get("cost")
        if not isinstance(cost, int | float) or isinstance(cost, bool):
            price_in, price_out = self.cfg.price(model, tier.model)  # no figure in the response: use the price table
            cost = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
        return LLMResponse(
            content=content,
            data=_parse_json(content) if request.json_schema is not None else None,
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=round(float(cost), 8),
            latency_ms=latency_ms,
            fallback_used=is_fallback(model, tier),
        )

    # ------------------------------------------------------------------ main path
    def _cache_key(self, request: LLMRequest, body: dict[str, Any]) -> str | None:
        if self.cfg.cache_ttl_s <= 0 or request.temperature != 0:
            return None
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        return f"llm:{self.cfg.version}:{digest}"

    async def complete(self, request: LLMRequest) -> LLMResponse:
        key = self.cfg.api_key()
        if not key:
            raise LLMNotConfigured()
        body = self.body(request)
        cache_key = self._cache_key(request, body)
        prompt = "\n".join(f"[{m.role}] {m.content}" for m in request.messages)[:_TRACE_CHARS]
        trace_input = {"tier": request.tier, "schema": request.schema_name if request.json_schema else None,
                       "max_tokens": request.max_tokens, "temperature": request.temperature, "prompt": prompt}

        if cache_key:
            stored = await self.redis.get(cache_key)
            if stored:
                hit = LLMResponse.model_validate_json(stored)
                hit.cache_hit, hit.cost_usd, hit.latency_ms = True, 0.0, 0  # nothing was spent this time
                LLM_CALLS.labels(request.tier, "cache_hit").inc()
                async with self.tracer.step(request.run_id, request.agent, "llm_call", tool="openrouter",
                                            input=trace_input, parent_step=request.parent_step) as span:
                    span.set(model=hit.model, tokens_in=hit.tokens_in, tokens_out=hit.tokens_out, cache_hit=True,
                             output=hit.content[:_TRACE_CHARS])
                return hit

        # Refused before any money is spent: raises BudgetExceeded (HTTP 409).
        estimate_tokens, estimate_cost = self._estimate(request, body)
        await self.budgets.check(request.run_id, tokens=estimate_tokens, cost_usd=estimate_cost)
        await self.budgets.reserve(request.run_id, "steps")

        async with self.tracer.step(request.run_id, request.agent, "llm_call", tool="openrouter",
                                    input=trace_input, parent_step=request.parent_step) as span:
            span.set(model=self.tier(request.tier).model)
            start = time.perf_counter()
            try:
                payload, retries = await self._call(body, key)
            except LLMError as exc:
                exc.message = self._scrub(exc.message)[:300]
                exc.args = (f"{exc.status}: {exc.message}",)
                LLM_CALLS.labels(request.tier, "error").inc()
                await self.budgets.release(request.run_id, "steps")
                raise
            except BaseException:
                await self.budgets.release(request.run_id, "steps")
                raise
            result = self._response(request, payload, int((time.perf_counter() - start) * 1000))
            span.set(model=result.model, tokens_in=result.tokens_in, tokens_out=result.tokens_out,
                     cost_usd=result.cost_usd, retries=retries, output=result.content[:_TRACE_CHARS])

        await self.budgets.add(request.run_id, tokens=result.tokens_in + result.tokens_out, cost_usd=result.cost_usd)
        LLM_CALLS.labels(request.tier, "ok").inc()
        LLM_TOKENS.labels("in").inc(result.tokens_in)
        LLM_TOKENS.labels("out").inc(result.tokens_out)
        LLM_COST.inc(result.cost_usd)
        if result.fallback_used:
            LLM_FALLBACKS.labels(request.tier).inc()
        if cache_key:
            await self.redis.set(cache_key, result.model_dump_json(), ex=self.cfg.cache_ttl_s)
        return result
