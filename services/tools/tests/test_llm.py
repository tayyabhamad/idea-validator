"""POST /llm: the OpenRouter proxy. Usage and cost, errors, fallbacks, the cache and the key."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest
import respx
from iv_tools.config import Tier
from iv_tools.llm import is_fallback, strict_schema
from prometheus_client import REGISTRY

OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
KEY = "sk-or-test-SECRET-0123456789"
PRIMARY = "anthropic/claude-haiku-5.5"
FALLBACK = "openai/gpt-6-luna"
SCHEMA = {
    "type": "object",
    "title": "Judgement",
    "properties": {
        "score": {"type": "number", "minimum": 0, "maximum": 5},
        "reason": {"type": "string", "default": ""},
        "default": {"type": "string"},  # a property that happens to be called "default" must survive
    },
    "required": ["score"],
}
REQUEST: dict[str, Any] = {
    "run_id": "run_l",
    "agent": "skeptic",
    "tier": "agent",
    "messages": [
        {"role": "system", "content": "You are a careful reviewer. Reply with JSON."},
        {"role": "user", "content": "Idea: a notes app for students."},
    ],
    "json_schema": SCHEMA,
    "schema_name": "Judgement",
    "temperature": 0.2,
    "max_tokens": 300,
    "parent_step": 7,
}


def completion(model: str = PRIMARY, content: str = '{"score": 3.5, "reason": "ok"}', **usage: Any) -> dict[str, Any]:
    return {
        "id": "gen-1",
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": usage or {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150, "cost": 0.000027},
    }


@pytest.fixture(autouse=True)
def _key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)


def llm_calls(env) -> list[dict[str, Any]]:
    return [record for record in env.traces if record["kind"] == "llm_call"]


# --------------------------------------------------------------------------- success


async def test_success_reads_usage_and_cost_and_traces_the_call(env, web: respx.MockRouter) -> None:
    route = web.post(OPENROUTER).respond(200, json=completion())

    response = await env.client.post("/llm", json=REQUEST)

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == '{"score": 3.5, "reason": "ok"}' and body["data"] == {"score": 3.5, "reason": "ok"}
    assert (body["model"], body["tokens_in"], body["tokens_out"], body["cost_usd"]) == (PRIMARY, 120, 30, 0.000027)
    assert body["fallback_used"] is False and body["cache_hit"] is False and body["latency_ms"] >= 0

    sent = json.loads(route.calls.last.request.content)
    assert sent["model"] == PRIMARY and sent["models"] == [PRIMARY, FALLBACK]  # tier "agent" in config/models.yaml
    assert sent["messages"] == REQUEST["messages"]
    # Tier "agent" has temperature: false and reasoning: false in config/models.yaml.
    assert "temperature" not in sent and sent["max_tokens"] == 300
    assert sent["reasoning"] == {"enabled": False}
    assert sent["provider"] == {"require_parameters": True}
    fmt = sent["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["name"] == "Judgement" and fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"]["additionalProperties"] is False
    assert fmt["json_schema"]["schema"]["required"] == ["score", "reason", "default"]
    assert route.calls.last.request.headers["authorization"] == f"Bearer {KEY}"

    (record,) = llm_calls(env)
    assert (record["run_id"], record["agent"], record["tool"], record["parent_step"]) == ("run_l", "skeptic", "openrouter", 7)
    assert (record["model"], record["tokens_in"], record["tokens_out"], record["cost_usd"]) == (PRIMARY, 120, 30, 0.000027)
    assert record["cache_hit"] is False and record["error"] is None and record["latency_ms"] >= 0

    state = (await env.client.get("/budget/run_l")).json()
    assert (state["tokens"], state["steps"], state["pages"], state["cost_usd"]) == (150, 1, 0, 0.000027)


async def test_tier_settings_decide_temperature_and_reasoning(env, web: respx.MockRouter) -> None:
    """config/models.yaml: tier "bulk" keeps the temperature and switches reasoning off."""
    route = web.post(OPENROUTER).respond(200, json=completion(model="deepseek/deepseek-v4.1-flash-1017"))

    response = await env.client.post("/llm", json={**REQUEST, "tier": "bulk"})

    assert response.status_code == 200
    sent = json.loads(route.calls.last.request.content)
    assert sent["temperature"] == 0.2 and sent["reasoning"] == {"enabled": False}


def test_tier_settings_default_to_sending_everything() -> None:
    from iv_tools.config import parse_llm

    models = {"base_url": "https://example.invalid/v1", "tiers": {
        "agent": {"model": "a/one"},
        "judge": {"model": "a/two", "temperature": False},
        "bulk": {"model": "a/three", "reasoning": False},
    }}
    tiers = parse_llm(models, {}).tiers
    assert (tiers["agent"].temperature, tiers["agent"].reasoning) == (True, True)
    assert (tiers["judge"].temperature, tiers["judge"].reasoning) == (False, True)
    assert (tiers["bulk"].temperature, tiers["bulk"].reasoning) == (True, False)


async def test_plain_text_request_sends_no_response_format(env, web: respx.MockRouter) -> None:
    route = web.post(OPENROUTER).respond(200, json=completion(content="Looks fine."))
    request = {**REQUEST, "json_schema": None, "tier": "bulk"}
    body = (await env.client.post("/llm", json=request)).json()
    sent = json.loads(route.calls.last.request.content)
    assert "response_format" not in sent and "provider" not in sent
    assert sent["model"] == "deepseek/deepseek-v4.1-flash-1017"
    assert body["content"] == "Looks fine." and body["data"] is None


async def test_fenced_or_invalid_json_is_left_for_the_caller_to_validate(env, web: respx.MockRouter) -> None:
    web.post(OPENROUTER).mock(
        side_effect=[
            httpx.Response(200, json=completion(content='```json\n{"score": 2}\n```')),
            httpx.Response(200, json=completion(content="I think the score is 2")),
        ]
    )
    assert (await env.client.post("/llm", json=REQUEST)).json()["data"] == {"score": 2}
    second = (await env.client.post("/llm", json=REQUEST)).json()
    assert second["data"] is None and second["content"] == "I think the score is 2"


# --------------------------------------------------------------------------- errors


async def test_error_inside_http_200_is_retried_then_reported(env, web: respx.MockRouter) -> None:
    failure = {"error": {"code": 502, "message": "Provider returned error"}, "user_id": "u"}
    route = web.post(OPENROUTER).respond(200, json=failure)

    response = await env.client.post("/llm", json=REQUEST)

    assert response.status_code == 502
    assert response.json() == {"detail": "llm_upstream_error", "upstream_status": 502, "message": "Provider returned error"}
    assert route.call_count == 2 and len(env.sleeps) == 1  # llm.retries is 1
    (record,) = llm_calls(env)
    assert "Provider returned error" in record["error"] and record["tokens_in"] == 0
    assert (await env.client.get("/budget/run_l")).json()["steps"] == 0  # a failed call is not charged


async def test_error_inside_http_200_then_success(env, web: respx.MockRouter) -> None:
    web.post(OPENROUTER).mock(
        side_effect=[
            httpx.Response(200, json={"error": {"code": 429, "message": "Rate limited upstream"}}),
            httpx.Response(200, json=completion()),
        ]
    )
    response = await env.client.post("/llm", json=REQUEST)
    assert response.status_code == 200 and response.json()["data"] == {"score": 3.5, "reason": "ok"}
    (record,) = llm_calls(env)
    assert record["retries"] == 1 and record["error"] is None


async def test_generation_error_in_the_choice_is_an_error(env, web: respx.MockRouter) -> None:
    payload = {"model": PRIMARY, "choices": [{"finish_reason": "error", "error": {"code": 503, "message": "overloaded"}}]}
    web.post(OPENROUTER).respond(200, json=payload)
    response = await env.client.post("/llm", json=REQUEST)
    assert response.status_code == 502 and response.json()["upstream_status"] == 503


async def test_request_the_provider_rejects_is_not_retried(env, web: respx.MockRouter) -> None:
    route = web.post(OPENROUTER).respond(402, json={"error": {"code": 402, "message": "Insufficient credits"}})
    response = await env.client.post("/llm", json=REQUEST)
    assert response.status_code == 424 and response.json()["upstream_status"] == 402
    assert route.call_count == 1 and env.sleeps == []


async def test_provider_timeout(env, web: respx.MockRouter) -> None:
    route = web.post(OPENROUTER).mock(side_effect=httpx.ReadTimeout("slow"))
    response = await env.client.post("/llm", json=REQUEST)
    assert response.status_code == 502 and response.json()["upstream_status"] == 408
    assert route.call_count == 2


async def test_missing_key_is_reported_without_calling_out(env, web: respx.MockRouter, monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    route = web.post(OPENROUTER).respond(200, json=completion())
    response = await env.client.post("/llm", json=REQUEST)
    assert response.status_code == 503 and response.json() == {"detail": "llm_not_configured"}
    assert route.call_count == 0


# --------------------------------------------------------------------------- fallback


async def test_fallback_model_is_recorded_and_priced_from_the_table(env, web: respx.MockRouter) -> None:
    usage = {"prompt_tokens": 2000, "completion_tokens": 1000}  # no cost figure in the response
    web.post(OPENROUTER).respond(200, json=completion(model=FALLBACK, **usage))
    before = REGISTRY.get_sample_value("iv_llm_fallbacks_total", {"tier": "agent"}) or 0.0

    body = (await env.client.post("/llm", json=REQUEST)).json()

    assert body["model"] == FALLBACK and body["fallback_used"] is True
    assert body["cost_usd"] == pytest.approx((2000 * 0.10 + 1000 * 0.50) / 1_000_000)  # prices in config/models.yaml
    assert REGISTRY.get_sample_value("iv_llm_fallbacks_total", {"tier": "agent"}) == before + 1
    assert llm_calls(env)[0]["model"] == FALLBACK


def test_a_dated_id_of_the_first_choice_is_not_a_fallback() -> None:
    tier = Tier(model=PRIMARY, fallbacks=(FALLBACK,))
    assert is_fallback(PRIMARY, tier) is False
    assert is_fallback(f"{PRIMARY}-20261001", tier) is False
    assert is_fallback(FALLBACK, tier) is True
    assert is_fallback("mistral/other", tier) is True
    assert is_fallback("openai/gpt-6-luna", Tier(model="openai/gpt-6", fallbacks=("openai/gpt-6-luna",))) is True


# --------------------------------------------------------------------------- cache


async def test_identical_request_at_temperature_zero_is_served_from_the_cache(env, web: respx.MockRouter) -> None:
    route = web.post(OPENROUTER).respond(200, json=completion())
    request = {**REQUEST, "temperature": 0}

    first = (await env.client.post("/llm", json=request)).json()
    second = (await env.client.post("/llm", json=request)).json()

    assert route.call_count == 1
    assert first["cache_hit"] is False and second["cache_hit"] is True
    assert second["data"] == first["data"] and second["cost_usd"] == 0.0
    assert [record["cache_hit"] for record in llm_calls(env)] == [False, True]
    state = (await env.client.get("/budget/run_l")).json()
    assert (state["steps"], state["tokens"]) == (1, 150)  # the cached answer cost nothing

    await env.client.post("/llm", json=REQUEST)  # temperature 0.2 is never cached
    await env.client.post("/llm", json=REQUEST)
    assert route.call_count == 3


# --------------------------------------------------------------------------- the key


async def test_key_never_appears_in_a_response_a_log_line_a_trace_or_redis(
    env, web: respx.MockRouter, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    web.post(OPENROUTER).mock(
        side_effect=[
            httpx.Response(200, json=completion()),
            httpx.Response(200, json=completion()),
            # A provider that echoes the key back in its error message, in a 4xx and inside a 200.
            httpx.Response(401, json={"error": {"code": 401, "message": f"Invalid key {KEY} supplied"}}),
            httpx.Response(200, json={"error": {"code": 400, "message": f"Bad request made with {KEY}"}}),
            httpx.Response(500, text=f"upstream crashed while handling Bearer {KEY}"),
            httpx.Response(500, text=f"upstream crashed while handling Bearer {KEY}"),
        ]
    )
    await env.client.put("/budget/run_l/caps", json={"steps": 50})
    responses = [
        await env.client.post("/llm", json={**REQUEST, "temperature": 0}),
        await env.client.post("/llm", json={**REQUEST, "temperature": 0}),  # cache hit
        await env.client.post("/llm", json=REQUEST),
        await env.client.post("/llm", json=REQUEST),  # 401
        await env.client.post("/llm", json=REQUEST),  # error in 200
        await env.client.post("/llm", json=REQUEST),  # 500 twice
        await env.client.get("/budget/run_l"),
        await env.client.get("/sources"),
        await env.client.get("/metrics"),
    ]
    assert [r.status_code for r in responses] == [200, 200, 200, 424, 424, 502, 200, 200, 200]

    seen = [response.text for response in responses]
    seen += [json.dumps(dict(response.headers)) for response in responses]
    seen.append(caplog.text)
    seen += [record.getMessage() for record in caplog.records]
    captured = capsys.readouterr()
    seen += [captured.out, captured.err]
    seen.append(json.dumps(env.traces))
    redis = env.runtime.redis
    for name in await redis.keys("*"):
        kind = await redis.type(name)
        if kind == "string":
            seen.append(await redis.get(name))
        elif kind == "hash":
            seen.append(json.dumps(await redis.hgetall(name)))
        elif kind == "stream":
            seen.append(json.dumps(await redis.xrange(name)))
    assert len(env.traces) == 6 and captured.out.count('"llm_call"') == 6  # the trace lines really were captured
    assert all(KEY not in text for text in seen)
    assert "[redacted]" in responses[3].text and "[redacted]" in responses[5].text


# --------------------------------------------------------------------------- schema shaping


def test_strict_schema_closes_objects_and_keeps_names() -> None:
    schema = {
        "type": "object",
        "properties": {
            "items": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/Item"}},
            "extra": {"type": "object", "additionalProperties": True},
            "note": {"anyOf": [{"type": "string", "maxLength": 50}, {"type": "null"}], "default": None},
        },
        "$defs": {"Item": {"type": "object", "properties": {"n": {"type": "integer", "minimum": 0, "default": 1}}}},
    }
    out = strict_schema(schema)
    assert out["required"] == ["items", "extra", "note"] and out["additionalProperties"] is False
    assert out["properties"]["items"] == {"type": "array", "items": {"$ref": "#/$defs/Item"}}
    assert out["properties"]["extra"] == {"type": "object", "additionalProperties": True}  # a free-form map stays open
    assert out["properties"]["note"] == {"anyOf": [{"type": "string"}, {"type": "null"}]}
    assert out["$defs"]["Item"] == {
        "type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"], "additionalProperties": False,
    }
    assert "default" in schema["properties"]["note"]  # the caller's schema is not modified
