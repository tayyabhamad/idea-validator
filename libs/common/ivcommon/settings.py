"""Settings come from environment variables (ConfigMaps and Secrets on Kubernetes).

Nothing here defaults to localhost: defaults are the Kubernetes Service names, and
docker-compose uses the same names, so no image has a host baked in.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    # service URLs
    gateway_url: str = field(default_factory=lambda: _env("GATEWAY_URL", "http://gateway:8000"))
    profile_url: str = field(default_factory=lambda: _env("PROFILE_URL", "http://profile:8000"))
    orchestrator_url: str = field(default_factory=lambda: _env("ORCHESTRATOR_URL", "http://orchestrator:8000"))
    scouts_url: str = field(default_factory=lambda: _env("SCOUTS_URL", "http://scouts:8000"))
    tools_url: str = field(default_factory=lambda: _env("TOOLS_URL", "http://tools:8000"))
    kb_url: str = field(default_factory=lambda: _env("KB_URL", "http://kb:8000"))
    analyst_url: str = field(default_factory=lambda: _env("ANALYST_URL", "http://analyst:8000"))
    ideation_url: str = field(default_factory=lambda: _env("IDEATION_URL", "http://ideation:8000"))
    validators_url: str = field(default_factory=lambda: _env("VALIDATORS_URL", "http://validators:8000"))
    scorer_url: str = field(default_factory=lambda: _env("SCORER_URL", "http://scorer:8000"))
    verdict_url: str = field(default_factory=lambda: _env("VERDICT_URL", "http://verdict:8000"))
    critic_url: str = field(default_factory=lambda: _env("CRITIC_URL", "http://critic:8000"))
    agentops_url: str = field(default_factory=lambda: _env("AGENTOPS_URL", "http://agentops:8000"))
    model_server_url: str = field(default_factory=lambda: _env("MODEL_SERVER_URL", "http://model-server:8080"))
    # data stores
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql://iv:iv@postgres:5432/iv"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://redis:6379/0"))
    qdrant_url: str = field(default_factory=lambda: _env("QDRANT_URL", "http://qdrant:6333"))
    # files mounted from ConfigMaps or baked into the image
    config_dir: str = field(default_factory=lambda: _env("CONFIG_DIR", "/config"))
    rubrics_dir: str = field(default_factory=lambda: _env("RUBRICS_DIR", "/rubrics"))
    prompts_dir: str = field(default_factory=lambda: _env("PROMPTS_DIR", "/prompts"))
    trace_dir: str = field(default_factory=lambda: _env("TRACE_DIR", "/data/traces"))
    # versions recorded on every verdict and used in cache keys
    rubrics_version: str = field(default_factory=lambda: _env("RUBRICS_VERSION", "r1"))
    prompts_version: str = field(default_factory=lambda: _env("PROMPTS_VERSION", "p1"))


settings = Settings()
