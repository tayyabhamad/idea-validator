"""Settings of the tool layer, read from `tools.yaml` and `models.yaml`."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ivcommon.settings import settings


class ConfigError(ValueError):
    """A config file is missing or has a wrong value."""


def config_path(name: str) -> Path:
    """The mounted ConfigMap file if present, otherwise the repository's own config file."""
    mounted = Path(settings.config_dir) / name
    if mounted.exists():
        return mounted
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / name
        if candidate.exists():
            return candidate
    raise ConfigError(f"{name} not found: set CONFIG_DIR")


def _read(name: str) -> dict[str, Any]:
    raw = yaml.safe_load(config_path(name).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError(f"{name} is not a mapping")
    return raw


# --------------------------------------------------------------------------- fetch


@dataclass(frozen=True)
class Rate:
    requests: int
    per_s: float


@dataclass(frozen=True)
class DomainRule:
    host: str
    rate: Rate
    rate_without_token: Rate | None = None
    methods: tuple[str, ...] = ("GET",)
    cache_ttl_s: int = 0
    auth_env: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def token(self) -> str:
        """The API token for this host, read from the environment at call time. Never stored."""
        return os.getenv(self.auth_env, "").strip() if self.auth_env else ""

    def active_rate(self) -> Rate:
        if self.auth_env and self.rate_without_token and not self.token():
            return self.rate_without_token
        return self.rate


@dataclass(frozen=True)
class FetchConfig:
    version: str
    user_agent: str
    domains: dict[str, DomainRule]
    timeout_s: float = 15.0
    connect_timeout_s: float = 5.0
    max_bytes: int = 5_000_000
    max_text_chars: int = 200_000
    retries: int = 2
    backoff_base_s: float = 1.0
    backoff_max_s: float = 10.0
    robots_ttl_s: int = 86400
    robots_error_ttl_s: int = 300


def _rate(raw: Any, host: str) -> Rate:
    try:
        rate = Rate(requests=int(raw["requests"]), per_s=float(raw["per_s"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"domain {host}: rate needs requests and per_s") from exc
    if rate.requests < 1 or rate.per_s <= 0:
        raise ConfigError(f"domain {host}: rate must be positive")
    return rate


def parse_fetch(raw: dict[str, Any]) -> FetchConfig:
    domains: dict[str, DomainRule] = {}
    for host, row in (raw.get("domains") or {}).items():
        row = row or {}
        name = str(host).strip().lower()
        methods = tuple(str(m).upper() for m in (row.get("methods") or ["GET"]))
        if not set(methods) <= {"GET", "POST"}:
            raise ConfigError(f"domain {name}: methods may only be GET and POST")
        domains[name] = DomainRule(
            host=name,
            rate=_rate(row.get("rate"), name),
            rate_without_token=_rate(row["rate_without_token"], name) if row.get("rate_without_token") else None,
            methods=methods,
            cache_ttl_s=int(row.get("cache_ttl_s", 0)),
            auth_env=str(row.get("auth_env", "")),
            headers={str(k): str(v) for k, v in (row.get("headers") or {}).items()},
        )
    if not domains:
        raise ConfigError("tools.yaml lists no domains")
    user_agent = str(raw.get("user_agent", "")).strip()
    if not user_agent:
        raise ConfigError("tools.yaml needs a user_agent")
    f = raw.get("fetch") or {}
    return FetchConfig(
        version=str(raw.get("tools_version", "t0")),
        user_agent=user_agent,
        domains=domains,
        timeout_s=float(f.get("timeout_s", 15)),
        connect_timeout_s=float(f.get("connect_timeout_s", 5)),
        max_bytes=int(f.get("max_bytes", 5_000_000)),
        max_text_chars=int(f.get("max_text_chars", 200_000)),
        retries=int(f.get("retries", 2)),
        backoff_base_s=float(f.get("backoff_base_s", 1.0)),
        backoff_max_s=float(f.get("backoff_max_s", 10)),
        robots_ttl_s=int(f.get("robots_ttl_s", 86400)),
        robots_error_ttl_s=int(f.get("robots_error_ttl_s", 300)),
    )


# --------------------------------------------------------------------------- llm


@dataclass(frozen=True)
class Tier:
    model: str
    fallbacks: tuple[str, ...] = ()
    temperature: bool = True  # False: requests of this tier carry no temperature (models.yaml says why)
    reasoning: bool = True  # False: requests of this tier ask the model not to think before answering

    @property
    def models(self) -> list[str]:
        return [self.model, *self.fallbacks]


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    tiers: dict[str, Tier]
    prices: dict[str, tuple[float, float]]  # model -> (USD per million input, per million output)
    version: str = "mdl0"
    key_env: str = "OPENROUTER_API_KEY"
    timeout_s: float = 40.0
    retries: int = 1
    backoff_base_s: float = 1.0
    backoff_max_s: float = 5.0
    strict_schema: bool = True
    cache_ttl_s: int = 86400
    title: str = "idea-validator"

    def api_key(self) -> str:
        """Read at call time, never stored, logged or returned."""
        return os.getenv(self.key_env, "").strip()

    def price(self, model: str, fallback_model: str = "") -> tuple[float, float]:
        if model in self.prices:
            return self.prices[model]
        for name, price in self.prices.items():  # a dated or suffixed id of a listed model
            if model and (model.startswith(name) or name.startswith(model)):
                return price
        return self.prices.get(fallback_model, (0.0, 0.0))


def parse_llm(models: dict[str, Any], tools: dict[str, Any]) -> LLMConfig:
    try:
        tiers = {
            str(name): Tier(
                model=str(row["model"]),
                fallbacks=tuple(str(m) for m in (row.get("fallbacks") or [])),
                temperature=row.get("temperature", True) is not False,
                reasoning=row.get("reasoning", True) is not False,
            )
            for name, row in models["tiers"].items()
        }
        prices = {
            str(name): (float(row["in"]), float(row["out"])) for name, row in (models.get("prices") or {}).items()
        }
        base_url = str(models["base_url"]).rstrip("/")
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"models.yaml is missing or has a wrong value: {exc}") from exc
    missing = {"agent", "bulk", "judge"} - set(tiers)
    if missing:
        raise ConfigError(f"models.yaml has no tier for: {', '.join(sorted(missing))}")
    row = tools.get("llm") or {}
    return LLMConfig(
        base_url=base_url,
        tiers=tiers,
        prices=prices,
        version=str(models.get("models_version", "mdl0")),
        key_env=str(row.get("key_env", "OPENROUTER_API_KEY")),
        timeout_s=float(row.get("timeout_s", 40)),
        retries=int(row.get("retries", 1)),
        backoff_base_s=float(row.get("backoff_base_s", 1.0)),
        backoff_max_s=float(row.get("backoff_max_s", 5)),
        strict_schema=bool(row.get("strict_schema", True)),
        cache_ttl_s=int(row.get("cache_ttl_s", 0)),
        title=str(row.get("title", "idea-validator")),
    )


# --------------------------------------------------------------------------- everything


@dataclass(frozen=True)
class ToolsConfig:
    fetch: FetchConfig
    llm: LLMConfig
    budget_ttl_s: int = 604800


def load_config() -> ToolsConfig:
    tools = _read("tools.yaml")
    return ToolsConfig(
        fetch=parse_fetch(tools),
        llm=parse_llm(_read("models.yaml"), tools),
        budget_ttl_s=int((tools.get("budget") or {}).get("ttl_s", 604800)),
    )
