"""Run budgets: caps, the 409 refusal, extension, and what is and is not counted."""

from __future__ import annotations

import asyncio

import fakeredis
import pytest
import respx
from iv_tools.budget import BudgetExceeded, Budgets

OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
YC = "https://yc-oss.github.io/api/batches"
LLM_REQUEST = {
    "run_id": "run_b",
    "agent": "ideator",
    "tier": "agent",
    "messages": [{"role": "user", "content": "Give me one idea."}],
    "max_tokens": 300,
}
COMPLETION = {
    "model": "anthropic/claude-haiku-5.5",
    "choices": [{"message": {"role": "assistant", "content": "A notes app."}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 40, "completion_tokens": 10, "cost": 0.00001},
}


async def test_fetch_past_the_page_cap_gives_409(env, web: respx.MockRouter) -> None:
    route = web.get(url__startswith=YC).respond(200, json=[{"name": "Acme"}])
    caps = await env.client.put("/budget/run_b/caps", json={"tokens": 80000, "pages": 1, "steps": 120, "cost_usd": 0.05})
    assert caps.json()["caps"] == {"tokens": 80000, "pages": 1, "steps": 120, "cost_usd": 0.05}

    first = await env.client.post("/fetch", json={"url": f"{YC}/fall-2026.json", "run_id": "run_b"})
    second = await env.client.post("/fetch", json={"url": f"{YC}/summer-2026.json", "run_id": "run_b"})

    assert first.status_code == 200 and first.json()["blocked"] is False
    assert second.status_code == 409
    assert second.json() == {"detail": "budget_exceeded", "exceeded": ["pages"]}
    assert route.call_count == 1  # the refused page was never requested
    state = (await env.client.get("/budget/run_b")).json()
    assert state["pages"] == 1 and state["exceeded"] == ["pages"]

    # A cached page costs nothing, so it is still served when the budget is used up.
    cached = await env.client.post("/fetch", json={"url": f"{YC}/fall-2026.json", "run_id": "run_b"})
    assert cached.status_code == 200 and cached.json()["cache_hit"] is True
    assert (await env.client.get("/budget/run_b")).json()["pages"] == 1


async def test_extend_raises_the_caps_and_the_run_continues(env, web: respx.MockRouter) -> None:
    web.get(url__startswith=YC).respond(200, json=[])
    await env.client.put("/budget/run_b/caps", json={"tokens": 1000, "pages": 1, "steps": 10, "cost_usd": 0.01})
    await env.client.post("/fetch", json={"url": f"{YC}/a.json", "run_id": "run_b"})
    assert (await env.client.post("/fetch", json={"url": f"{YC}/b.json", "run_id": "run_b"})).status_code == 409

    extended = await env.client.post("/budget/run_b/extend", json={"pages": 2, "cost_usd": 0.05})

    assert extended.status_code == 200
    body = extended.json()
    assert body["caps"] == {"tokens": 1000, "pages": 3, "steps": 10, "cost_usd": pytest.approx(0.06)}
    assert body["pages"] == 1 and body["exceeded"] == []
    assert (await env.client.post("/fetch", json={"url": f"{YC}/b.json", "run_id": "run_b"})).status_code == 200
    assert (await env.client.post("/fetch", json={"url": f"{YC}/c.json", "run_id": "run_b"})).status_code == 200
    assert (await env.client.post("/fetch", json={"url": f"{YC}/d.json", "run_id": "run_b"})).status_code == 409


async def test_llm_call_that_would_pass_the_token_or_cost_cap_gives_409(env, web: respx.MockRouter, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    route = web.post(OPENROUTER).respond(200, json=COMPLETION)

    await env.client.put("/budget/run_b/caps", json={"tokens": 200})  # the call may use up to 300 output tokens
    refused = await env.client.post("/llm", json=LLM_REQUEST)
    assert refused.status_code == 409 and refused.json() == {"detail": "budget_exceeded", "exceeded": ["tokens"]}

    await env.client.put("/budget/run_b/caps", json={"tokens": 100000, "cost_usd": 0.00001})
    refused = await env.client.post("/llm", json=LLM_REQUEST)
    assert refused.status_code == 409 and refused.json()["exceeded"] == ["cost_usd"]
    assert route.call_count == 0 and env.traces == []  # nothing was spent and nothing was called

    await env.client.put("/budget/run_b/caps", json={"tokens": 100000, "cost_usd": 0.05})
    assert (await env.client.post("/llm", json=LLM_REQUEST)).status_code == 200
    state = (await env.client.get("/budget/run_b")).json()
    assert (state["tokens"], state["steps"], state["cost_usd"]) == (50, 1, 0.00001)


async def test_llm_step_cap(env, web: respx.MockRouter, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    web.post(OPENROUTER).respond(200, json=COMPLETION)
    await env.client.put("/budget/run_b/caps", json={"steps": 2})
    statuses = [(await env.client.post("/llm", json=LLM_REQUEST)).status_code for _ in range(3)]
    assert statuses == [200, 200, 409]
    assert (await env.client.get("/budget/run_b")).json()["steps"] == 2


async def test_empty_run_id_is_not_budgeted(env, web: respx.MockRouter) -> None:
    web.get(url__startswith=YC).respond(200, json=[])
    for name in ("a", "b", "c"):
        assert (await env.client.post("/fetch", json={"url": f"{YC}/{name}.json"})).status_code == 200
    assert await env.runtime.redis.keys("budget:*") == []


async def test_caps_are_absolute_and_zero_removes_a_cap(env) -> None:
    unknown = (await env.client.get("/budget/never_seen")).json()
    assert unknown == {"run_id": "never_seen", "tokens": 0, "pages": 0, "steps": 0, "cost_usd": 0.0, "caps": {}, "exceeded": []}

    await env.client.put("/budget/run_b/caps", json={"tokens": 500, "pages": 5})
    state = (await env.client.put("/budget/run_b/caps", json={"tokens": 900})).json()
    assert state["caps"] == {"tokens": 900}  # not added to the old value, and pages is no longer capped
    assert 0 < await env.runtime.redis.ttl("budget:run_b") <= 604800
    # Extending a field that has no cap leaves it unlimited.
    assert (await env.client.post("/budget/run_b/extend", json={"pages": 10})).json()["caps"] == {"tokens": 900}


async def test_parallel_calls_cannot_both_take_the_last_unit() -> None:
    budgets = Budgets(fakeredis.FakeAsyncRedis(decode_responses=True))
    await budgets.redis.hset(budgets.key("run_x"), mapping={"cap:pages": 2})

    async def take() -> bool:
        try:
            await budgets.reserve("run_x", "pages")
        except BudgetExceeded as exc:
            assert exc.exceeded == ["pages"]
            return False
        return True

    results = await asyncio.gather(*(take() for _ in range(6)))
    assert sum(results) == 2 and (await budgets.state("run_x")).pages == 2
    await budgets.release("run_x", "pages")
    assert (await budgets.state("run_x")).pages == 1


async def test_ready_checks_redis(env, monkeypatch) -> None:
    assert (await env.client.get("/ready")).status_code == 200

    async def down() -> bool:
        raise ConnectionError("redis is gone")

    monkeypatch.setattr(env.runtime.redis, "ping", down)
    response = await env.client.get("/ready")
    assert response.status_code == 503 and response.json() == {"ready": False, "service": "tools"}
    assert (await env.client.get("/health")).json() == {"status": "ok", "service": "tools"}
