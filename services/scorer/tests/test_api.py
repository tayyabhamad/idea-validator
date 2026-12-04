"""HTTP tests for the scorer service."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from iv_scorer import engine, main
from iv_scorer.config import ScorerConfig

from ivcommon.schemas import EvidenceItem, LLMResponse

client = TestClient(main.app)
GOOD = {"score": 3, "confidence": 0.7, "evidence_ids": ["gh_2#c1"], "reason": "A home-made workaround exists."}


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    def use(name: str) -> None:
        monkeypatch.setattr(main, "_config", ScorerConfig(backend=name))

    yield use


def body(evidence: list[EvidenceItem]) -> dict[str, Any]:
    return {
        "run_id": "run_2", "dimension": "demand_pain", "idea_text": "An invoice chaser for freelancers.",
        "evidence": [item.model_dump(mode="json") for item in evidence], "features": {"n_cards": 2},
    }


def test_health() -> None:
    assert client.get("/health").json() == {"status": "ok", "service": "scorer"}


def test_default_backend_is_read_from_models_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "_config", None)
    monkeypatch.delenv("SCORER_BACKEND", raising=False)
    assert main.config().backend in ("local", "hosted") and main.config().model == "scorer-lora@v1"
    monkeypatch.setattr(main, "_config", None)
    monkeypatch.setenv("SCORER_BACKEND", "local")
    assert main.config().backend == "local"


def test_ready_with_the_hosted_backend_needs_only_the_rubrics(backend: Any) -> None:
    backend("hosted")
    with respx.mock:  # any HTTP call would fail here
        assert client.get("/ready").status_code == 200


def test_ready_with_the_local_backend_follows_the_model_server(backend: Any) -> None:
    backend("local")
    with respx.mock:
        respx.get("http://model-server:8080/health").mock(
            return_value=httpx.Response(503, json={"error": {"code": 503, "message": "Loading model"}})
        )
        assert client.get("/ready").status_code == 503
    with respx.mock:
        respx.get("http://model-server:8080/health").mock(return_value=httpx.Response(200, json={"status": "ok"}))
        assert client.get("/ready").json() == {"ready": True, "service": "scorer"}


def test_score_endpoint_abstains_without_evidence(backend: Any) -> None:
    backend("hosted")
    with respx.mock:
        response = client.post("/score", json=body([]))
    assert response.status_code == 200
    result = response.json()
    assert result["abstained"] is True and result["score"] is None and result["rubric_version"] == "demand_pain@v1"


def test_score_endpoint_returns_the_model_judgment(
    backend: Any, monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem]
) -> None:
    async def llm_json(**kwargs: Any) -> Any:
        return kwargs["schema"].model_validate(GOOD), LLMResponse(content=json.dumps(GOOD), model="anthropic/claude-haiku-5.5")

    backend("hosted")
    monkeypatch.setattr(engine, "llm_json", llm_json)
    result = client.post("/score", json=body(evidence)).json()
    assert result == {
        "dimension": "demand_pain", "score": 3.0, "confidence": 0.7, "evidence_ids": ["gh_2#c1"],
        "features": {"n_cards": 2}, "reason": GOOD["reason"], "rubric_version": "demand_pain@v1",
        "model": "anthropic/claude-haiku-5.5", "abstained": False,
    }


def test_score_endpoint_passes_a_budget_refusal_on_as_409(backend: Any, evidence: list[EvidenceItem]) -> None:
    backend("hosted")
    refusal = {"detail": "budget_exceeded", "exceeded": ["cost_usd", "tokens"]}
    with respx.mock:
        respx.post("http://tools:8000/llm").mock(return_value=httpx.Response(409, json=refusal))
        response = client.post("/score", json=body(evidence))
    assert response.status_code == 409 and response.json() == refusal


def test_unknown_dimension_is_rejected(evidence: list[EvidenceItem]) -> None:
    assert client.post("/score", json={**body(evidence), "dimension": "vibes"}).status_code == 422


def test_metrics_expose_the_fallback_counter(backend: Any, evidence: list[EvidenceItem]) -> None:
    backend("local")
    with respx.mock:
        respx.post("http://model-server:8080/v1/chat/completions").mock(return_value=httpx.Response(500))
        respx.post("http://tools:8000/llm").mock(
            return_value=httpx.Response(200, json={"content": json.dumps(GOOD), "model": "anthropic/claude-haiku-5.5"})
        )
        assert client.post("/score", json=body(evidence)).json()["model"] == "anthropic/claude-haiku-5.5"
    assert 'iv_scorer_fallback_total{dimension="demand_pain"}' in client.get("/metrics").text
