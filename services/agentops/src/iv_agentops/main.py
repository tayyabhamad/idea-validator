"""AgenticOps service (M13): trace intake and read-back, run list, summary, registry, drift, dashboard."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from prometheus_client import REGISTRY, Counter
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector

from ivcommon.schemas import TraceRecord
from ivcommon.service import create_app

from .index import RunRow
from .service import OpsService

RECORDS = Counter("iv_ops_trace_records_total", "Trace records received", ["agent", "kind"])
DRIFT_RUNS = Counter("iv_ops_drift_reports_total", "Drift reports built", ["status"])
DASHBOARD = Path(__file__).with_name("dashboard.html")

_service: OpsService | None = None


def service() -> OpsService:
    """One service object per process. It reads `agentops.yaml` once; a changed ConfigMap needs a rollout."""
    global _service
    if _service is None:
        _service = OpsService()
    return _service


class SummaryCollector(Collector):
    """The figures of `GET /summary` as Prometheus gauges, computed from the same records at scrape time."""

    def collect(self) -> Iterator[Metric]:
        if _service is None:
            return
        numbers = _service.summary()

        def gauge(name: str, text: str, label: str, values: dict[str, float]) -> Metric:
            family = GaugeMetricFamily(name, text, labels=[label])
            for key, value in values.items():
                family.add_metric([key], float(value))
            return family

        cost, latency, cache = numbers["cost"], numbers["latency"]["per_agent"], numbers["cache"]
        blocked, approvals = numbers["blocked_injections"], numbers["approvals"]
        yield gauge("iv_ops_runs", "Runs seen, by status", "status", numbers["runs"]["by_status"])
        yield gauge("iv_ops_verdicts", "Verdicts produced, by label", "verdict", numbers["verdicts"])
        yield gauge("iv_ops_cost_per_verdict_usd", "Average cost of one verdict in USD", "verdict", {
            "all": cost["per_verdict_usd"], **{label: item["avg_cost_usd"] for label, item in cost["by_verdict"].items()},
        })
        yield gauge("iv_ops_cost_usd", "Cost of all recorded steps in USD", "scope", {"all": cost["total_usd"]})
        yield gauge("iv_ops_agent_latency_avg_ms", "Average step latency per agent", "agent",
                    {agent: item["avg_ms"] for agent, item in latency.items()})
        yield gauge("iv_ops_agent_latency_p95_ms", "95th percentile step latency per agent", "agent",
                    {agent: item["p95_ms"] for agent, item in latency.items()})
        yield gauge("iv_ops_cache_hit_rate", "Share of cache lookups answered from the cache", "layer", {
            "all": cache["rate"], **{layer: item["rate"] for layer, item in cache["by_layer"].items()},
        })
        yield gauge("iv_ops_scorer_fallbacks", "Scores where the local model failed and the hosted model was asked",
                    "dimension", {name: item["fallbacks"] for name, item in numbers["fallbacks"]["by_dimension"].items()})
        yield gauge("iv_ops_approvals", "Approval requests answered, by decision", "decision", approvals["by_decision"])
        yield gauge("iv_ops_blocked_injections", "Injection attempts stopped, by rail", "rail",
                    {"input_guard": blocked["input_guard"], "sanitiser": blocked["sanitiser"]})


REGISTRY.register(SummaryCollector())


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ops = service()
    await asyncio.to_thread(ops.load)  # rebuild the numbers from the trace files before the first request
    await ops.flushed()
    yield


async def _ready() -> bool:
    return await service().ready()


app = create_app("agentops", ready=_ready, lifespan=lifespan)


@app.post("/trace", status_code=202)
async def post_trace(payload: TraceRecord | list[TraceRecord]) -> dict[str, int]:
    """Store one record or a list. The answer does not wait for the index."""
    records = payload if isinstance(payload, list) else [payload]
    try:
        accepted = await service().ingest(records)
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"trace not stored: {type(exc).__name__}") from exc
    for record in records:
        RECORDS.labels(record.agent, record.kind).inc()
    return {"accepted": accepted}


@app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
async def get_trace(run_id: str) -> list[TraceRecord]:
    records = await asyncio.to_thread(service().trace, run_id)
    if records is None:
        raise HTTPException(status_code=404, detail=f"no trace for run {run_id}")
    return records


@app.get("/runs", response_model=list[RunRow])
async def get_runs(limit: int = Query(50, ge=1, le=500)) -> list[RunRow]:
    """The most recently updated runs with their cost, latency and status."""
    return await service().runs(limit)


@app.get("/summary")
async def get_summary() -> dict[str, Any]:
    return service().summary()


@app.get("/registry")
async def get_registry() -> dict[str, Any]:
    return await asyncio.to_thread(service().registry)


@app.post("/drift/run")
async def post_drift_run() -> dict[str, Any]:
    report = await service().run_drift()
    DRIFT_RUNS.labels(report["status"]).inc()
    return report


@app.get("/drift/latest")
async def get_drift_latest() -> dict[str, Any]:
    report = await service().latest_drift()
    if report is None:
        raise HTTPException(status_code=404, detail="no drift report yet")
    return report


@app.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard() -> HTMLResponse:
    """One self-contained page: no script, font or style is loaded from anywhere else."""
    page = DASHBOARD.read_text(encoding="utf-8")
    return HTMLResponse(page.replace("__REFRESH_MS__", str(service().config.refresh_seconds * 1000)))
