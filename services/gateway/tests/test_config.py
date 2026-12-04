"""Rules from config/gateway.yaml, and CORS from the environment."""

from __future__ import annotations

import copy
from typing import Any

import httpx
import pytest
import yaml
from iv_gateway.config import ConfigError, Limit, default_path, load_config, parse_config
from iv_gateway.main import build_app, cors_origins


def raw_rules() -> dict[str, Any]:
    return dict(yaml.safe_load(default_path().read_text(encoding="utf-8")))


def test_rules_are_read_from_gateway_yaml() -> None:
    rules = load_config()
    assert rules.version == "g1" and rules.token_ttl_minutes == 720
    assert rules.general == Limit(window_seconds=60, per_user=300, per_ip=600)
    assert rules.runs == Limit(window_seconds=60, per_user=6, per_ip=12)
    assert rules.runs.per_user < rules.general.per_user and rules.runs.per_ip < rules.general.per_ip  # stricter
    assert rules.trusted_proxy_hops == 1 and rules.keepalive_seconds == 10


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("auth", "token_ttl_minutes", 0),
        ("rate_limits", "trusted_proxy_hops", -1),
        ("sse", "keepalive_seconds", 0),
        ("upstream", "timeout_seconds", 0),
    ],
)
def test_values_that_make_no_sense_are_refused(section: str, key: str, value: int) -> None:
    raw = copy.deepcopy(raw_rules())
    raw[section][key] = value
    with pytest.raises(ConfigError):
        parse_config(raw)


def test_a_missing_value_or_a_zero_limit_is_refused() -> None:
    missing = copy.deepcopy(raw_rules())
    del missing["rate_limits"]["runs"]
    with pytest.raises(ConfigError, match="runs"):
        parse_config(missing)
    zero = copy.deepcopy(raw_rules())
    zero["rate_limits"]["general"]["per_user"] = 0
    with pytest.raises(ConfigError):
        parse_config(zero)


def test_cors_origins_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert cors_origins() == []  # nothing is allowed unless it is listed
    monkeypatch.setenv("CORS_ORIGINS", "http://ui.idea-validator.test, https://idea-validator.example ,")
    assert cors_origins() == ["http://ui.idea-validator.test", "https://idea-validator.example"]


async def test_only_listed_origins_get_cors_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://ui.idea-validator.test")
    transport = httpx.ASGITransport(app=build_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
        preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
        allowed = await client.options("/validate", headers={"Origin": "http://ui.idea-validator.test", **preflight})
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "http://ui.idea-validator.test"
        assert "authorization" in allowed.headers["access-control-allow-headers"].lower()

        stream = await client.options("/runs/run_1/events", headers={
            "Origin": "http://ui.idea-validator.test", "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,last-event-id",
        })
        assert stream.status_code == 200  # the stream reader may send Last-Event-ID

        other = await client.options("/validate", headers={"Origin": "http://evil.test", **preflight})
        assert other.status_code == 400 and "access-control-allow-origin" not in other.headers

        simple = await client.get("/health", headers={"Origin": "http://ui.idea-validator.test"})
        assert simple.headers["access-control-allow-origin"] == "http://ui.idea-validator.test"
        assert "retry-after" in simple.headers["access-control-expose-headers"].lower()
