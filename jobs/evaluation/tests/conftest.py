"""Fixtures for the evaluation harness tests: a run status and a trace shaped like the ones the
gateway returns. No service, network or model is used."""

from __future__ import annotations

import json
from typing import Any

import pytest
from iv_evaluation.config import load_config

from ivcommon.schemas import DIMENSIONS

KB_IDS = ["card_a#c0", "card_b#c0", "card_c#c1", "card_d#c0"]
PROFILE = {
    "skills": ["python"], "hours_per_week": 10, "weeks_available": 12, "team_size": 3,
    "compute": "laptop", "goal": "course_project", "interests": ["testing"],
}


def make_scores(value: float | None = 3.0, ids: list[str] | None = None) -> list[dict[str, Any]]:
    cited = KB_IDS[:2] if ids is None else ids
    return [
        {"dimension": dimension, "score": value, "confidence": 0.9 if value is not None else 0.0,
         "evidence_ids": cited if value is not None else [], "abstained": value is None, "reason": "Fixture."}
        for dimension in DIMENSIONS
    ]


def make_request(value: float = 3.0, **facts: Any) -> dict[str, Any]:
    """What the orchestrator sends to the Verdict Engine: six equal scores, healthy facts."""
    return {
        "idea_id": "idea_1", "version": 1, "run_id": "run_1", "profile": {"user_id": "u1", **PROFILE},
        "scores": make_scores(value),
        "facts": {"n_sources": 5, "n_platforms": 3, "effort_hours": 60, "risk_blockers": [], "duplicates": [], **facts},
    }


def make_verdict(label: str = "PIVOT", scores: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "idea_id": "idea_1", "version": 1, "run_id": "run_1", "verdict": label, "stability": "STABLE", "score": 60.0,
        "confidence": 0.9, "gates": {"evidence": "pass"}, "thresholds": {"T_go": 70, "T_no": 50, "floor": 1.5},
        "scores": make_scores() if scores is None else scores,
        "versions": {"engine": "m11@v1", "rubrics": "r1", "profile_weights": "w1"}, "reasons": ["Fixture reason."],
    }


def make_status(label: str = "PIVOT", scores: list[dict[str, Any]] | None = None, **changes: Any) -> dict[str, Any]:
    status = {
        "run_id": "run_1", "kind": "validate", "user_id": "u1", "status": "done", "state": "DONE", "questions": [],
        "approval": None, "error": None,
        "result": {"idea_id": "idea_1", "title": "Idea", "version": 1, "verdict": make_verdict(label, scores), "evidence": [], "cache_hit": False},
        "spend": {"run_id": "run_1", "tokens": 5200, "pages": 0, "steps": 31, "cost_usd": 0.004,
                  "caps": {"tokens": 60000, "pages": 20, "steps": 80, "cost_usd": 0.05}, "exceeded": []},
    }
    status.update(changes)
    return status


def make_trace(label: str = "PIVOT", request: dict[str, Any] | None = None, kb_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """The records of one Validate run, with the agent and tool names the services write."""
    ids = KB_IDS if kb_ids is None else kb_ids
    answer = json.dumps({"score": 3, "confidence": 0.9, "evidence_ids": ids[:1], "reason": "Two sources agree."})
    steps: list[tuple[str, str, str, Any, Any]] = [
        ("orchestrator", "decision", "run_start", {"kind": "validate"}, None),
        ("critic", "decision", "guard.input", {"kind": "idea"}, {"allowed": True, "flags": []}),
        ("orchestrator", "tool_call", "svc:kb:POST:/search", {"service": "kb", "path": "/search"},
         {"status": 200, "body": {"items": [{"evidence_id": evidence_id, "card_id": evidence_id.split("#")[0]} for evidence_id in ids[:2]]}}),
        ("kb", "tool_call", "search_kb", {"query": "idea"}, {"evidence_ids": ids, "n_cards": 3, "n_platforms": 2}),
        ("demand_pain", "tool_call", "kb.search", {"query": "idea"}, {"items": len(ids), "cards": 3}),
        ("scorer", "decision", "score", {"dimension": "demand_pain"}, {"score": 3, "evidence_ids": ids[:1], "abstained": False}),
        ("scorer", "llm_call", "model-server", {"dimension": "demand_pain"}, answer),
        ("risk", "llm_call", "openrouter", {"prompt": "risk@v1"}, '{"blockers": [], "concerns": ["one platform"]}'),
        ("orchestrator", "tool_call", "svc:verdict:POST:/verdict",
         {"service": "verdict", "method": "POST", "path": "/verdict", "body": request or make_request()},
         {"status": 200, "body": {"verdict": label, "score": 60.0}}),
        ("orchestrator", "decision", "result", {"kind": "validate"}, {"verdict": label}),
    ]
    return [
        {"run_id": "run_1", "step_id": number, "agent": agent, "kind": kind, "tool": tool, "input": step_input, "output": output,
         "tokens_in": 400 if kind == "llm_call" else 0, "tokens_out": 40 if kind == "llm_call" else 0,
         "cost_usd": 0.002 if tool == "openrouter" else 0.0, "latency_ms": 20}
        for number, (agent, kind, tool, step_input, output) in enumerate(steps, 1)
    ]


@pytest.fixture(scope="session")
def config() -> dict[str, Any]:
    return load_config()


@pytest.fixture
def settings(config: dict[str, Any]) -> dict[str, Any]:
    return config["behaviour"]
