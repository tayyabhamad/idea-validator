"""Register, login, bearer tokens and the user's own profile."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
import respx
from iv_gateway.auth import issue_token, verify_token

PROFILE = "http://profile:8000"
USER = "u_sana"
STORED_PROFILE = {"user_id": USER, "skills": ["python"], "hours_per_week": 8, "weeks_available": 10, "team_size": 2,
                  "compute": "laptop", "goal": "portfolio", "interests": ["health"], "version": 3}


async def test_register_creates_the_user_and_returns_a_working_token(api: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    create = upstream.post(f"{PROFILE}/users").respond(201, json={"user_id": USER, "email": "sana@example.com"})
    response = await api.post("/auth/register", json={"email": " Sana@Example.com ", "password": "correct-horse-9"})

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == USER and verify_token(body["token"]) == USER
    assert json.loads(create.calls.last.request.content) == {"email": "sana@example.com", "password": "correct-horse-9"}

    upstream.get(f"{PROFILE}/profiles/{USER}").respond(json=STORED_PROFILE)
    mine = await api.get("/profile", headers={"Authorization": f"Bearer {body['token']}"})
    assert mine.status_code == 200 and mine.json()["version"] == 3


async def test_register_with_a_taken_email_is_409(api: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    upstream.post(f"{PROFILE}/users").respond(409, json={"detail": "email already registered"})
    response = await api.post("/auth/register", json={"email": "sana@example.com", "password": "correct-horse-9"})
    assert response.status_code == 409 and response.json() == {"detail": "email already registered"}


async def test_login_returns_a_token_for_the_verified_user(api: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    upstream.post(f"{PROFILE}/users/verify").respond(json={"user_id": USER, "email": "sana@example.com"})
    response = await api.post("/auth/login", json={"email": "sana@example.com", "password": "correct-horse-9"})
    assert response.status_code == 200
    assert response.json()["user_id"] == USER and verify_token(response.json()["token"]) == USER


async def test_login_with_a_wrong_password_is_401(api: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    upstream.post(f"{PROFILE}/users/verify").respond(401, json={"detail": "wrong email or password"})
    response = await api.post("/auth/login", json={"email": "sana@example.com", "password": "guess"})
    assert response.status_code == 401 and "token" not in response.json()


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": "correct-horse-9"},
        {"email": "sana@example.com", "password": "short"},
        {"email": "sana@example.com"},
        {"password": "correct-horse-9"},
        {"email": "sana@example.com", "password": "x" * 200},
    ],
)
async def test_register_input_is_validated_before_profile_is_called(
    api: httpx.AsyncClient, upstream: respx.MockRouter, body: dict[str, str]
) -> None:
    create = upstream.post(f"{PROFILE}/users").respond(201, json={"user_id": USER})
    assert (await api.post("/auth/register", json=body)).status_code == 422
    assert create.call_count == 0


@pytest.mark.parametrize("path", ["/profile", "/ideas", "/runs/run_1", "/runs/run_1/events", "/runs/run_1/trace",
                                  "/ops/summary", "/compare?a=idea_1&b=idea_2", "/ideas/idea_1/versions"])
async def test_missing_token_is_401_on_every_protected_route(api: httpx.AsyncClient, upstream: respx.MockRouter, path: str) -> None:
    response = await api.get(path)
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert len(upstream.calls) == 0  # nothing behind the gateway was asked


@pytest.mark.parametrize("path", ["/validate", "/discover", "/runs/run_1/answer", "/runs/run_1/approve",
                                  "/ideas/idea_1/challenge", "/ideas/idea_1/whatif"])
async def test_missing_token_is_401_on_every_protected_post(api: httpx.AsyncClient, upstream: respx.MockRouter, path: str) -> None:
    assert (await api.post(path, json={})).status_code == 401
    assert len(upstream.calls) == 0


async def test_invalid_tokens_are_401(api: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    now = datetime.now(UTC)
    forged = jwt.encode({"sub": USER, "exp": now + timedelta(hours=1)}, "another-secret-of-at-least-32-bytes!", algorithm="HS256")
    no_subject = jwt.encode({"exp": now + timedelta(hours=1)}, "test-only-secret-at-least-thirty-two-bytes", algorithm="HS256")
    unsigned = jwt.encode({"sub": USER, "exp": now + timedelta(hours=1)}, None, algorithm="none")
    expired = issue_token(USER, 60, now=now - timedelta(hours=2))
    for header in (
        "Bearer not-a-jwt", f"Bearer {forged}", f"Bearer {no_subject}", f"Bearer {unsigned}", f"Bearer {expired}",
        f"Basic {issue_token(USER, 60)}", issue_token(USER, 60),
    ):
        response = await api.get("/profile", headers={"Authorization": header})
        assert response.status_code == 401, header
    assert len(upstream.calls) == 0


async def test_token_lifetime_comes_from_gateway_yaml(rules) -> None:  # type: ignore[no-untyped-def]
    claims = jwt.decode(issue_token(USER, rules.token_ttl_minutes), "test-only-secret-at-least-thirty-two-bytes", algorithms=["HS256"])
    assert claims["exp"] - claims["iat"] == rules.token_ttl_minutes * 60 == 12 * 3600


async def test_health_ready_and_metrics_need_no_token(api: httpx.AsyncClient) -> None:
    assert (await api.get("/health")).json() == {"status": "ok", "service": "gateway"}
    assert (await api.get("/ready")).status_code == 200
    assert (await api.get("/metrics")).status_code == 200


async def test_the_api_schema_pages_are_not_served_to_the_public(api: httpx.AsyncClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await api.get(path)).status_code == 404


async def test_without_jwt_secret_the_gateway_is_not_ready_and_issues_nothing(
    api: httpx.AsyncClient, upstream: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JWT_SECRET")
    upstream.post(f"{PROFILE}/users/verify").respond(json={"user_id": USER})
    assert (await api.get("/ready")).status_code == 503
    assert (await api.post("/auth/login", json={"email": "sana@example.com", "password": "correct-horse-9"})).status_code == 503
    assert (await api.get("/profile", headers={"Authorization": "Bearer anything"})).status_code == 503


async def test_profile_edit_is_validated_and_stored_for_the_token_user(
    api: httpx.AsyncClient, upstream: respx.MockRouter, auth: dict[str, str]
) -> None:
    store = upstream.put(f"{PROFILE}/profiles/{USER}").respond(json={**STORED_PROFILE, "hours_per_week": 6, "version": 4})
    response = await api.put("/profile", headers=auth, json={"hours_per_week": 6, "user_id": "u_someone_else", "version": 99})

    assert response.status_code == 200 and response.json()["version"] == 4
    assert json.loads(store.calls.last.request.content) == {"hours_per_week": 6.0}  # only what was sent, never the id

    for bad in ({"hours_per_week": 500}, {"goal": "world_domination"}, {"team_size": 0}, {"compute": "mainframe"}):
        assert (await api.put("/profile", headers=auth, json=bad)).status_code == 422
    assert store.call_count == 1
