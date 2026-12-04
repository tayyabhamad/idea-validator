"""Test wiring: the app is called in-process, Redis is fakeredis, other services are mocked with respx."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import replace

import fakeredis
import httpx
import pytest
import respx
from iv_gateway import config as gateway_config
from iv_gateway import store
from iv_gateway.auth import issue_token
from iv_gateway.config import GatewayConfig, Limit, load_config
from iv_gateway.main import app

PROFILE = "http://profile:8000"
ORCHESTRATOR = "http://orchestrator:8000"
AGENTOPS = "http://agentops:8000"
USER = "u_sana"


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-only-secret-at-least-thirty-two-bytes")


@pytest.fixture(autouse=True)
def rules() -> Iterator[GatewayConfig]:
    """The repository's gateway.yaml, with a short keep-alive so stream tests do not wait."""
    value = replace(load_config(), keepalive_seconds=0.05)
    gateway_config.configure(value)
    yield value
    gateway_config.configure(None)


@pytest.fixture
def set_limits() -> Iterator[object]:
    def apply(general: Limit | None = None, runs: Limit | None = None) -> None:
        current = gateway_config.config()
        gateway_config.configure(replace(current, general=general or current.general, runs=runs or current.runs))

    yield apply


@pytest.fixture
async def redis() -> AsyncIterator[fakeredis.FakeAsyncRedis]:
    client = fakeredis.FakeAsyncRedis(decode_responses=True)
    store.configure(client)
    yield client
    await client.aclose()
    store.configure(None)


@pytest.fixture
async def api(redis: fakeredis.FakeAsyncRedis) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
        yield client


@pytest.fixture
def upstream() -> Iterator[respx.MockRouter]:
    """Every call to another service must be mocked: an unexpected one fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(USER, 60)}"}
