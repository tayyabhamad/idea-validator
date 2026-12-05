"""Behaviour of the scorer: validation, retry, fallback and abstention. No network and no model:
the llama.cpp server and the tool layer are mocked with respx, or `llm_json` is patched or replayed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from iv_scorer import engine
from iv_scorer.config import ScorerConfig, parse_config
from iv_scorer.engine import BudgetRefused, bound_schema, parse_output, score
from iv_scorer.prompting import build_messages
from iv_scorer.rubrics import load_rubric
from prometheus_client import REGISTRY

from ivcommon.clients import LLMOutputError, _prompt_key
from ivcommon.schemas import EvidenceItem, LLMResponse, RubricScoreRequest, TraceRecord
from ivcommon.trace import Tracer

LOCAL = ScorerConfig(backend="local")
HOSTED = ScorerConfig(backend="hosted")
MODEL_SERVER = "http://model-server:8080/v1/chat/completions"
TOOLS_LLM = "http://tools:8000/llm"
HOSTED_MODEL = "anthropic/claude-haiku-5.5"
GOOD = {"score": 4, "confidence": 0.8, "evidence_ids": ["hn_1#c0"], "reason": "Late payment recurs and costs time."}
tracer = Tracer("scorer")


def request(evidence: list[EvidenceItem], dimension: str = "demand_pain") -> RubricScoreRequest:
    return RubricScoreRequest(
        run_id="run_1", dimension=dimension, idea_text="An invoice chaser for freelancers.",  # type: ignore[arg-type]
        evidence=evidence, features={"n_cards": 2, "n_platforms": 2}, parent_step=7,
    )


def chat(content: str) -> httpx.Response:
    """A llama.cpp /v1/chat/completions reply."""
    return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 410, "completion_tokens": 38},
    })


def hosted(content: str) -> httpx.Response:
    """A tool layer /llm reply."""
    return httpx.Response(200, json={"content": content, "model": HOSTED_MODEL, "tokens_in": 400, "tokens_out": 40})


def fallbacks(dimension: str = "demand_pain") -> float:
    return REGISTRY.get_sample_value("iv_scorer_fallback_total", {"dimension": dimension}) or 0.0


def fake_llm_json(reply: dict[str, Any] | Exception, calls: list[dict[str, Any]]) -> Any:
    async def llm_json(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if isinstance(reply, Exception):
            raise reply
        return kwargs["schema"].model_validate(reply), LLMResponse(content=json.dumps(reply), model=HOSTED_MODEL)

    return llm_json


# --------------------------------------------------------------------------- no evidence


@respx.mock
async def test_no_evidence_abstains_without_a_model_call(
    monkeypatch: pytest.MonkeyPatch, traces: list[TraceRecord]
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(GOOD, calls))
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(GOOD)))

    for config in (LOCAL, HOSTED):
        result = await score(request([]), config, tracer)
        assert result.abstained and result.score is None and result.evidence_ids == []
        assert result.rubric_version == "demand_pain@v1" and result.model == ""
    assert local.call_count == 0 and calls == []
    assert [record.kind for record in traces] == ["decision", "decision"]
    assert traces[0].output == {"abstained": True, "why": "no_evidence"}


# --------------------------------------------------------------------------- local backend


@respx.mock
async def test_local_model_gives_a_valid_score(evidence: list[EvidenceItem], traces: list[TraceRecord]) -> None:
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(GOOD)))
    result = await score(request(evidence), LOCAL, tracer)

    assert (result.score, result.confidence, result.evidence_ids) == (4, 0.8, ["hn_1#c0"])
    assert result.model == "scorer-lora@v1" and result.rubric_version == "demand_pain@v1"
    assert not result.abstained and result.reason == GOOD["reason"]

    body = json.loads(local.calls.last.request.content)
    assert body["messages"] == build_messages(
        "demand_pain", load_rubric("demand_pain"), "An invoice chaser for freelancers.", evidence,
        {"n_cards": 2, "n_platforms": 2}, None,
    )
    assert body["temperature"] <= 0.2 and body["max_tokens"] <= 300
    schema = body["response_format"]["json_schema"]["schema"]
    assert body["response_format"]["type"] == "json_schema"
    assert schema["required"] == ["score", "confidence", "evidence_ids", "reason"]
    assert schema["properties"]["evidence_ids"]["items"]["enum"] == ["hn_1#c0", "gh_2#c1"]

    decision, call = (next(r for r in traces if r.kind == kind) for kind in ("decision", "llm_call"))
    assert decision.parent_step == 7 and decision.model == "scorer-lora@v1"
    assert call.parent_step == decision.step_id and call.tokens_in == 410 and call.tokens_out == 38


@respx.mock
async def test_invalid_json_is_retried_once_and_the_retry_can_succeed(evidence: list[EvidenceItem]) -> None:
    before = fallbacks()
    local = respx.post(MODEL_SERVER).mock(side_effect=[chat("Sure! The score is 4."), chat(json.dumps(GOOD))])
    result = await score(request(evidence), LOCAL, tracer)

    assert result.score == 4 and result.model == "scorer-lora@v1"
    assert local.call_count == 2
    retry = json.loads(local.calls.last.request.content)["messages"]
    assert len(retry) == 3 and retry[2]["content"].startswith("Your last reply was rejected:")
    assert fallbacks() == before


@respx.mock
async def test_invalid_json_twice_falls_back_to_the_hosted_model(
    monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem], traces: list[TraceRecord]
) -> None:
    before = fallbacks()
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(GOOD, calls))
    local = respx.post(MODEL_SERVER).mock(return_value=chat('{"score": 4, "confidence": '))  # cut off mid-object

    result = await score(request(evidence), LOCAL, tracer)

    assert local.call_count == 2 and len(calls) == 1
    assert result.score == 4 and result.model == HOSTED_MODEL and not result.abstained
    assert fallbacks() == before + 1
    assert calls[0]["tier"] == "agent" and calls[0]["agent"] == "scorer" and calls[0]["run_id"] == "run_1"
    decision = next(r for r in traces if r.kind == "decision")
    assert decision.output["fallback"] is True and decision.model == HOSTED_MODEL
    assert calls[0]["parent_step"] == decision.step_id
    failed = [r for r in traces if r.kind == "llm_call"]
    assert len(failed) == 2 and all(r.error and r.error.startswith("invalid output") for r in failed)


@respx.mock
async def test_invalid_json_from_both_models_ends_in_an_abstention(
    evidence: list[EvidenceItem], traces: list[TraceRecord]
) -> None:
    """Retry, then fallback, then abstain: the real `llm_json` is used against a mocked tool layer."""
    before = fallbacks()
    local = respx.post(MODEL_SERVER).mock(return_value=chat("I cannot answer in JSON."))
    tools = respx.post(TOOLS_LLM).mock(return_value=hosted("```json\nnot json at all\n```"))

    result = await score(request(evidence), LOCAL, tracer)

    assert local.call_count == 2  # first try and one retry
    assert tools.call_count == 2  # llm_json's own first try and one retry
    assert result.abstained and result.score is None and result.evidence_ids == [] and result.confidence == 0
    assert result.reason.startswith("abstained:") and result.rubric_version == "demand_pain@v1"
    assert fallbacks() == before + 1
    assert next(r for r in traces if r.kind == "decision").output == {
        "abstained": True, "why": "invalid_output", "fallback": True,
    }


@respx.mock
async def test_model_server_down_falls_back_without_a_retry(
    monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem]
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(GOOD, calls))
    local = respx.post(MODEL_SERVER).mock(return_value=httpx.Response(500, text="model not loaded"))

    result = await score(request(evidence), LOCAL, tracer)
    assert local.call_count == 1 and len(calls) == 1
    assert result.model == HOSTED_MODEL and result.score == 4


@respx.mock
async def test_a_busy_model_server_sends_the_score_to_the_hosted_model_at_once(
    monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem], traces: list[TraceRecord]
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(GOOD, calls))
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(GOOD)))
    config = ScorerConfig(backend="local", local_slots=1, local_queue_s=0.05)
    slots = engine._local_slots(1)
    await slots.acquire()  # another score holds the only slot
    try:
        result = await score(request(evidence), config, tracer)
    finally:
        slots.release()

    assert local.call_count == 0 and len(calls) == 1
    assert result.model == HOSTED_MODEL and result.score == 4
    busy = next(r for r in traces if r.kind == "llm_call")
    assert busy.error is not None and busy.error.startswith("model server busy")
    assert next(r for r in traces if r.kind == "decision").output["fallback"] is True


@respx.mock
async def test_a_free_slot_is_used_and_given_back(evidence: list[EvidenceItem]) -> None:
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(GOOD)))
    config = ScorerConfig(backend="local", local_slots=1, local_queue_s=0.05)
    for _ in range(3):  # one slot, three scores one after another: each finds it free again
        assert (await score(request(evidence), config, tracer)).model == "scorer-lora@v1"
    assert local.call_count == 3


def test_the_slot_settings_are_read_from_the_config() -> None:
    raw = {"scorer": {"backend": "local", "local_slots": 3, "local_queue_s": 4}}
    assert (parse_config(raw).local_slots, parse_config(raw).local_queue_s) == (3, 4.0)
    assert (parse_config({}).local_slots, parse_config({}).local_queue_s) == (2, 10.0)


async def test_the_hosted_model_gets_room_for_its_longer_answer(
    monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem]
) -> None:
    """Measured on the cluster: at 220 tokens the hosted model's answer (a longer reason, up to eight
    ids) was cut off mid-string in 14 of 27 calls, and 7 dimensions abstained."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(GOOD, calls))
    config = parse_config({"scorer": {"backend": "hosted", "hosted_max_tokens": 450}})

    await score(request(evidence), config, tracer)

    assert calls[0]["max_tokens"] == 450 and config.max_tokens == 220  # the local model keeps its own limit
    assert parse_config({}).hosted_max_tokens == 400


@respx.mock
async def test_an_evidence_id_that_was_not_supplied_is_rejected(
    monkeypatch: pytest.MonkeyPatch, evidence: list[EvidenceItem]
) -> None:
    invented = {**GOOD, "evidence_ids": ["hn_1#c0", "made_up_9#c0"]}
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "llm_json", fake_llm_json(LLMOutputError("scorer: invalid output after retry"), calls))
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(invented)))

    result = await score(request(evidence), LOCAL, tracer)

    assert local.call_count == 2 and len(calls) == 1
    assert "made_up_9#c0" in json.loads(local.calls.last.request.content)["messages"][2]["content"]
    assert result.abstained and result.evidence_ids == []


# --------------------------------------------------------------------------- hosted backend


@respx.mock
async def test_hosted_backend_rejects_an_unknown_evidence_id_then_accepts_the_corrected_reply(
    evidence: list[EvidenceItem],
) -> None:
    invented = {**GOOD, "evidence_ids": ["made_up_9#c0"]}
    tools = respx.post(TOOLS_LLM).mock(side_effect=[hosted(json.dumps(invented)), hosted(json.dumps(GOOD))])
    local = respx.post(MODEL_SERVER).mock(return_value=chat(json.dumps(GOOD)))

    result = await score(request(evidence), HOSTED, tracer)

    assert tools.call_count == 2 and local.call_count == 0
    assert "made_up_9#c0" in json.loads(tools.calls.last.request.content)["messages"][2]["content"]
    assert result.evidence_ids == ["hn_1#c0"] and result.model == HOSTED_MODEL and result.score == 4


@respx.mock
async def test_hosted_backend_abstains_when_the_tool_layer_fails(evidence: list[EvidenceItem]) -> None:
    before = fallbacks()
    respx.post(TOOLS_LLM).mock(return_value=httpx.Response(424, json={"detail": "provider answered 400"}))
    result = await score(request(evidence), HOSTED, tracer)
    assert result.abstained and fallbacks() == before  # nothing to fall back from


@respx.mock
async def test_a_budget_refusal_is_raised_and_not_turned_into_an_abstention(evidence: list[EvidenceItem]) -> None:
    """A run out of budget has to stop and ask the user. An abstention would let it go on to a verdict."""
    refusal = {"detail": "budget_exceeded", "exceeded": ["cost_usd"]}
    respx.post(TOOLS_LLM).mock(return_value=httpx.Response(409, json=refusal))
    with pytest.raises(BudgetRefused) as raised:
        await score(request(evidence), HOSTED, tracer)
    assert raised.value.exceeded == ["cost_usd"]
    # The same after the local model failed: the fallback call is refused, so the score is not given.
    respx.post(MODEL_SERVER).mock(return_value=httpx.Response(500))
    with pytest.raises(BudgetRefused):
        await score(request(evidence), LOCAL, tracer)


async def test_hosted_backend_replays_a_recorded_response(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, evidence: list[EvidenceItem]
) -> None:
    """Replayed `llm_json`: the recorded file is found by the hash of the exact prompt."""
    system, user = (m["content"] for m in build_messages(
        "risk", load_rubric("risk"), "An invoice chaser for freelancers.", evidence, {"n_cards": 2, "n_platforms": 2}, None,
    ))
    recorded = LLMResponse(content=json.dumps({**GOOD, "score": 3.5}), model=HOSTED_MODEL)
    path = tmp_path / "scorer" / f"{_prompt_key('scorer', system, user)}.json"
    path.parent.mkdir(parents=True)
    path.write_text(recorded.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LLM_REPLAY_DIR", str(tmp_path))

    result = await score(request(evidence, "risk"), HOSTED, tracer)
    assert (result.score, result.model, result.rubric_version) == (3.5, HOSTED_MODEL, "risk@v1")

    # A different prompt has no recording: the scorer abstains instead of failing.
    assert (await score(request(evidence, "learning"), HOSTED, tracer)).abstained


# --------------------------------------------------------------------------- validation in code


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        "[1, 2, 3]",
        json.dumps({**GOOD, "score": 7}),
        json.dumps({**GOOD, "score": -1}),
        json.dumps({**GOOD, "confidence": 1.5}),
        json.dumps({**GOOD, "evidence_ids": []}),
        json.dumps({**GOOD, "evidence_ids": ["other#c0"]}),
        json.dumps({k: v for k, v in GOOD.items() if k != "reason"}),
        json.dumps({**GOOD, "score": "high"}),
    ],
)
def test_parse_output_rejects(reply: str) -> None:
    with pytest.raises(ValueError):
        parse_output(reply, bound_schema(["hn_1#c0", "gh_2#c1"]))


def test_parse_output_accepts_fenced_json_and_removes_repeated_ids() -> None:
    reply = "```json\n" + json.dumps({**GOOD, "evidence_ids": ["gh_2#c1", "hn_1#c0", "gh_2#c1"]}) + "\n```"
    output = parse_output(reply, bound_schema(["hn_1#c0", "gh_2#c1"]))
    assert output.evidence_ids == ["gh_2#c1", "hn_1#c0"] and output.score == 4


def test_backend_comes_from_models_yaml_unless_the_environment_overrides_it() -> None:
    raw = {"scorer": {"model": "scorer-lora@v1", "backend": "hosted", "fallback_tier": "agent"}}
    assert parse_config(raw).backend == "hosted"
    assert parse_config(raw, "local") == ScorerConfig(backend="local", model="scorer-lora@v1", fallback_tier="agent")
    with pytest.raises(ValueError):
        parse_config(raw, "cloud")


def test_a_long_reason_is_cut_after_a_whole_sentence_or_word() -> None:
    from iv_scorer.engine import clip_reason

    sentences = "The evidence shows real demand. " * 30
    clipped = clip_reason(sentences, 100)
    assert clipped.endswith("demand.") and len(clipped) <= 100

    one_sentence = "word " * 60
    clipped = clip_reason(one_sentence, 100)
    assert clipped.endswith("word…") and len(clipped) <= 100
    assert clip_reason("  short\n reason ", 100) == "short reason"
