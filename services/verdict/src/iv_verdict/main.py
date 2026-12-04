"""Verdict Engine service (M11): POST /verdict, POST /whatif, GET /config."""

from __future__ import annotations

from typing import Any

from prometheus_client import Counter

from ivcommon.schemas import Verdict, VerdictRequest, WhatIfRequest
from ivcommon.service import create_app
from ivcommon.settings import settings

from .config import Rules, load_rules
from .engine import apply_change, decide

VERDICTS = Counter("iv_verdicts_total", "Verdicts issued", ["verdict", "stability"])

_rules: Rules | None = None


def rules() -> Rules:
    """Rules are read once from the ConfigMap file. A changed ConfigMap needs a rollout."""
    global _rules
    if _rules is None:
        _rules = load_rules()
    return _rules


async def _ready() -> bool:
    rules()
    return True


app = create_app("verdict", ready=_ready)


def _issue(request: VerdictRequest) -> Verdict:
    verdict = decide(request, rules(), rubrics_version=settings.rubrics_version)
    VERDICTS.labels(verdict.verdict, verdict.stability).inc()
    return verdict


@app.post("/verdict", response_model=Verdict)
async def post_verdict(request: VerdictRequest) -> Verdict:
    return _issue(request)


@app.post("/whatif", response_model=Verdict)
async def post_whatif(request: WhatIfRequest) -> Verdict:
    return _issue(apply_change(request.base, request.change))


@app.get("/config")
async def get_config() -> dict[str, Any]:
    return rules().public()
