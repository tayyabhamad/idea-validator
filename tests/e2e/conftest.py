"""The `system` fixture: all thirteen services wired together in this process. See `e2e_harness`."""

from __future__ import annotations

import asyncio
import importlib.util
import itertools
import logging
import sys
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import fakeredis
import httpx
import pytest
from argon2 import PasswordHasher
from e2e_harness import TODAY, FakeModel, FakeWeb, Mesh, System, edge_client, replace_caps
from iv_agentops import main as agentops_main
from iv_agentops.index import InMemoryTraceIndex
from iv_agentops.service import OpsService
from iv_analyst import main as analyst_main
from iv_analyst.repository import MemoryRepository as AnalystMemory
from iv_critic import main as critic_main
from iv_gateway import config as gateway_config
from iv_gateway import main as gateway_main
from iv_gateway import store as gateway_store
from iv_ideation import main as ideation_main
from iv_kb.config import load_config as load_kb_config
from iv_kb.kb import KnowledgeBase
from iv_kb.main import Runtime as KbRuntime
from iv_kb.main import build_app as build_kb_app
from iv_kb.memory import HashEmbedder, MemoryIndex, MemoryRepository, OverlapReranker
from iv_orchestrator import main as orchestrator_main
from iv_orchestrator.config import load_budgets
from iv_orchestrator.runtime import Runtime
from iv_profile import db as profile_db
from iv_profile import kv as profile_kv
from iv_profile import main as profile_main
from iv_profile.services import users as profile_users
from iv_scorer import main as scorer_main
from iv_scouts import main as scouts_main
from iv_scouts.runner import Scouts
from iv_tools import main as tools_main
from iv_validators import main as validators_main
from iv_verdict import main as verdict_main

from ivcommon import clients
from ivcommon.trace import Tracer

UNSET = (
    "LLM_REPLAY_DIR", "LLM_RECORD_DIR", "SCORER_BACKEND", "GITHUB_TOKEN", "PRODUCTHUNT_TOKEN", "DATABASE_URL",
    "CORS_ORIGINS", "EXPOSE_DOCS",
)


async def _no_sleep(seconds: float) -> None:
    """Waits the services take between requests to a public API. There is no public API to be polite to."""
    await asyncio.sleep(0)


@pytest.fixture
async def system(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[System]:
    monkeypatch.setenv("JWT_SECRET", "e2e-only-secret-at-least-thirty-two-bytes")
    monkeypatch.setenv("OPENROUTER_API_KEY", "e2e-not-a-real-key")
    for name in UNSET:
        monkeypatch.delenv(name, raising=False)
    # model-server (llama.cpp with the fine-tuned GGUF) is not part of this process, so the scorer
    # uses its hosted backend here, whatever config/models.yaml says; that model is faked below.
    monkeypatch.setenv("SCORER_BACKEND", "hosted")
    if importlib.util.find_spec("sniffio") is None:
        # httpx's ASGI transport tries `import sniffio` for every request. Where it is not installed, each
        # failed import searches the whole module path again (several milliseconds a request with this
        # repository's long path). Marked as missing, the import fails the same way without the search.
        monkeypatch.setitem(sys.modules, "sniffio", None)
    # One log line for each of the thousands of requests inside the process tells a reader nothing.
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.WARNING)

    # ------------------------------------------------------------------ Redis: one server for everyone
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)

    # ------------------------------------------------------------------ the network between services
    mesh = Mesh()
    internal = httpx.AsyncClient(transport=mesh)
    monkeypatch.setattr(clients, "_shared", internal)  # what every service uses to call another
    monkeypatch.setattr(Tracer, "_client", lambda self: internal)  # traces go to the real agentops app
    monkeypatch.setattr(Tracer, "_redis_client", lambda self: redis)  # step ids and live events

    # ------------------------------------------------------------------ the outside world
    model, web = FakeModel(), FakeWeb()
    edge = edge_client(model, web)

    # gateway
    gateway_config.configure(replace(gateway_config.load_config(), keepalive_seconds=0.05))
    gateway_store.configure(redis)
    # profile: SQLite built by the real migrations, cheap password hashes
    engine = profile_db.make_engine("sqlite://")
    profile_db.configure(engine)
    profile_db.run_migrations(engine)
    profile_kv.configure(fakeredis.FakeRedis(server=server, decode_responses=True))
    monkeypatch.setattr(profile_users, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    profile_users._decoy_hash.cache_clear()
    # orchestrator: the repository's budgets, no pause between retries
    orchestrator = Runtime(budgets=load_budgets().with_limits(retry_backoff_s=0.0))
    monkeypatch.setattr(orchestrator_main, "_runtime", orchestrator)
    # tools: its outgoing client is the edge; each fetch sees a later clock, so no rate-limit window is hit
    tools = tools_main.build_runtime(redis=redis, http=edge, sleep=_no_sleep)
    ticks = itertools.count(1_000, 10)
    tools.fetcher.clock = lambda: float(next(ticks))
    monkeypatch.setattr(tools_main, "_runtime", tools)
    # scouts
    monkeypatch.setattr(scouts_main, "_scouts", Scouts(sleep=_no_sleep, today=TODAY))
    # kb: its own in-memory repository, index, embedder and reranker
    kb_config = load_kb_config()
    kb = KnowledgeBase(MemoryRepository(), MemoryIndex(), HashEmbedder(kb_config.dense_dim), OverlapReranker(), kb_config)
    kb_app = build_kb_app(KbRuntime(kb=kb, redis=redis))
    # analyst
    analyst_main.use_repository(AnalystMemory())
    # agentops: trace files in a temporary folder, the in-memory run index
    ops = OpsService(trace_dir=tmp_path / "traces", index=InMemoryTraceIndex())
    monkeypatch.setattr(agentops_main, "_service", ops)
    # scorer: read its config again, so SCORER_BACKEND above applies
    monkeypatch.setattr(scorer_main, "_config", None)

    apps: dict[str, Any] = {
        "gateway": gateway_main.app, "profile": profile_main.app, "orchestrator": orchestrator_main.app,
        "scouts": scouts_main.app, "tools": tools_main.app, "kb": kb_app, "analyst": analyst_main.app,
        "ideation": ideation_main.app, "validators": validators_main.app, "scorer": scorer_main.app,
        "verdict": verdict_main.app, "critic": critic_main.app, "agentops": agentops_main.app,
    }
    for name, app in apps.items():
        mesh.mount(name, app)

    def set_caps(kind: str, **caps: float) -> None:
        orchestrator.budgets = replace_caps(orchestrator.budgets, kind, **caps)

    browser = httpx.AsyncClient(transport=mesh, base_url="http://gateway:8000")
    try:
        yield System(
            http=browser, mesh=mesh, model=model, web=web, redis=redis, wait_for_run=orchestrator.wait, set_caps=set_caps,
        )
    finally:
        running = [task for task in orchestrator._tasks.values() if not task.done()]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await ops.flushed()
        await browser.aclose()
        await internal.aclose()
        await edge.aclose()
        await redis.aclose()
        analyst_main.use_repository(None)
        gateway_store.configure(None)
        gateway_config.configure(None)
        profile_kv.configure(None)
        profile_db.dispose()
        profile_users._decoy_hash.cache_clear()
    assert not mesh.unrouted, f"a service tried to leave the process: {mesh.unrouted}"
    assert not web.unexpected, f"the tool layer fetched a page this test does not serve: {web.unexpected}"
    assert not mesh.crashes, "a service raised an unhandled exception:\n" + "\n".join(mesh.crashes)
