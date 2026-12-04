"""Gateway rules, loaded from the ConfigMap file `gateway.yaml`."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    """The rules file is missing a value or holds one that makes no sense."""


@dataclass(frozen=True)
class Limit:
    window_seconds: int
    per_user: int
    per_ip: int


@dataclass(frozen=True)
class GatewayConfig:
    version: str
    token_ttl_minutes: int
    general: Limit
    runs: Limit
    trusted_proxy_hops: int
    keepalive_seconds: float
    sse_batch: int
    upstream_timeout_s: float
    status_timeout_s: float


def default_path() -> Path:
    """The mounted ConfigMap if present, otherwise the repository's own config file."""
    mounted = Path(os.getenv("CONFIG_DIR", "/config")) / "gateway.yaml"
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "gateway.yaml"
        if candidate.exists():
            return candidate
    raise ConfigError("gateway.yaml not found: set CONFIG_DIR")


def _limit(raw: dict[str, Any]) -> Limit:
    limit = Limit(int(raw["window_seconds"]), int(raw["per_user"]), int(raw["per_ip"]))
    if min(limit.window_seconds, limit.per_user, limit.per_ip) <= 0:
        raise ConfigError("rate limit values must be positive")
    return limit


def parse_config(raw: dict[str, Any]) -> GatewayConfig:
    try:
        config = GatewayConfig(
            version=str(raw["gateway_version"]),
            token_ttl_minutes=int(raw["auth"]["token_ttl_minutes"]),
            general=_limit(raw["rate_limits"]["general"]),
            runs=_limit(raw["rate_limits"]["runs"]),
            trusted_proxy_hops=int(raw["rate_limits"]["trusted_proxy_hops"]),
            keepalive_seconds=float(raw["sse"]["keepalive_seconds"]),
            sse_batch=int(raw["sse"]["batch"]),
            upstream_timeout_s=float(raw["upstream"]["timeout_seconds"]),
            status_timeout_s=float(raw["upstream"]["status_timeout_seconds"]),
        )
    except KeyError as exc:
        raise ConfigError(f"gateway rules are missing {exc}") from exc
    if config.token_ttl_minutes <= 0:
        raise ConfigError("auth.token_ttl_minutes must be positive")
    if config.trusted_proxy_hops < 0:
        raise ConfigError("rate_limits.trusted_proxy_hops cannot be negative")
    if config.keepalive_seconds <= 0 or config.sse_batch <= 0:
        raise ConfigError("sse.keepalive_seconds and sse.batch must be positive")
    if config.upstream_timeout_s <= 0 or config.status_timeout_s <= 0:
        raise ConfigError("upstream timeouts must be positive")
    return config


def load_config(path: str | Path | None = None) -> GatewayConfig:
    file = Path(path) if path else default_path()
    return parse_config(yaml.safe_load(file.read_text(encoding="utf-8")))


_config: GatewayConfig | None = None


def config() -> GatewayConfig:
    """Read once. A changed ConfigMap needs a rollout."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def configure(value: GatewayConfig | None) -> None:
    """Replace the rules in force (tests), or pass None to read the file again."""
    global _config
    _config = value
