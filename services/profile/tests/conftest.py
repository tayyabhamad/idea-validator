"""Test wiring: SQLite in memory (built by the real migrations) and fakeredis. No network."""

from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from iv_profile import db, kv
from iv_profile.main import app
from iv_profile.services import users
from sqlalchemy import Engine


@pytest.fixture(autouse=True)
def cheap_hashes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Same algorithm (argon2id), smallest cost, so the suite does not spend its time hashing."""
    monkeypatch.setattr(users, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    users._decoy_hash.cache_clear()


@pytest.fixture
def redis() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def engine(redis: fakeredis.FakeRedis) -> Iterator[Engine]:
    """An empty in-memory database and a fake Redis, installed as the service's stores."""
    value = db.make_engine("sqlite://")
    db.configure(value)
    kv.configure(redis)
    yield value
    db.dispose()
    kv.configure(None)


@pytest.fixture
def client(engine: Engine) -> TestClient:
    db.run_migrations(engine)
    return TestClient(app)  # no `with`: start-up has its own tests in test_migrations.py


@pytest.fixture
def user_id(client: TestClient) -> str:
    response = client.post("/users", json={"email": "sana@example.com", "password": "correct-horse-9"})
    assert response.status_code == 201
    return str(response.json()["user_id"])
