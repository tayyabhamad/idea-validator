"""Prometheus metrics of the gateway."""

from __future__ import annotations

from prometheus_client import Counter

RUNS_STARTED = Counter("iv_gateway_runs_started_total", "Runs started through the gateway", ["kind"])
APPROVALS = Counter("iv_gateway_approvals_total", "Approval decisions forwarded to the orchestrator", ["decision"])
RATE_LIMITED = Counter("iv_gateway_rate_limited_total", "Requests refused with HTTP 429", ["bucket", "subject"])
