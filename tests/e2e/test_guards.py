"""Scenarios 7 and 8: a run that reaches its budget, and text that tries to give the model orders."""

from __future__ import annotations

import json
from typing import Any

from e2e_harness import INJECTION, System, corpus, deep_search_web, thin_corpus, tools_of

from ivcommon.schemas import DIMENSIONS

TITLE = "FlatSplit"
TEXT = (
    "A web app for university students in shared flats that tracks shared expenses, splits rent and utility bills "
    "automatically and reminds flatmates who have not paid."
)


async def test_a_run_that_reaches_its_budget_waits_for_approval_and_then_finishes(system: System) -> None:
    user = await system.sign_up()
    await system.seed(corpus())
    # Five model calls reach this cap and the scoring step needs seven. An approval adds the same amount
    # again, which is enough for the rest of the run. The cap is on steps, not on cost, because the
    # tool layer counts a step when a call starts (atomically) and books the cost when it returns:
    # with a cost cap, calls that start together can all get in, and where the run pauses depends on
    # timing. With a step cap exactly five calls are let through on any machine.
    system.set_caps("validate", steps=5)

    run_id, idea_id = await system.validate(user, TITLE, TEXT)
    asked = await system.told(run_id, "approval_request")
    waiting = await system.status(user, run_id)
    assert waiting["status"] == "waiting_approval" and waiting["state"] == "WAITING_APPROVAL"
    assert waiting["approval"] == asked["data"] and waiting["approval"]["action"] == "extend_budget"
    assert "steps" in waiting["approval"]["message"] and waiting["approval"]["estimate_cost_usd"] == 0.05
    assert waiting["result"] is None
    # Nothing was decided on half the scores: the run stopped inside the scoring step, before any verdict.
    states = [event["data"]["state"] for event in await _so_far(system, run_id) if event["type"] == "state"]
    assert states == ["INTAKE", "EVIDENCE", "SCORE"]
    assert system.mesh.count("verdict", "POST", "/verdict") == 0
    assert (await system.versions(user, idea_id))[0]["verdict"] is None
    spent = waiting["spend"]
    assert spent["steps"] == spent["caps"]["steps"] == 5 and spent["exceeded"] == ["steps"]
    assert spent["cost_usd"] > 0  # what the five calls cost is on the status the user sees at the prompt
    refused = [call for call in system.mesh.calls if call[0] == "tools" and call[2] == "/llm" and call[3] == 409]
    assert refused, "the tool layer refused the calls past the cap"
    paid_before = len(system.model.calls)

    await system.approve(user, run_id, True)
    result = await system.result(user, run_id)
    verdict = result["verdict"]
    assert [score["dimension"] for score in verdict["scores"]] == list(DIMENSIONS)
    assert not [score["dimension"] for score in verdict["scores"] if score["abstained"]]
    assert result["failed_scorers"] == [] and verdict["verdict"] in ("GO", "PIVOT", "NO-GO")
    # What was scored before the pause was kept; only the rest was paid for after it. A scorer step is
    # stored as a whole, and two of the four score two dimensions each: when the cap lets one of the pair
    # through and refuses the other, that one dimension is asked again after the approval. Which calls
    # get through the cap depends on timing, so the test allows that one repeat per two-dimension scorer.
    scored = system.model.of("ScoreOutput")
    assert len({call.system for call in scored}) == 6 and 6 <= len(scored) <= 8
    assert 0 < len(system.model.calls) - paid_before < 7
    done = await system.status(user, run_id)
    assert done["status"] == "done" and done["spend"]["caps"]["steps"] == 10 and done["spend"]["exceeded"] == []

    events = await system.events(user, run_id)
    kinds = [event["type"] for event in events if event["type"] in ("approval_request", "result")]
    assert kinds == ["approval_request", "result"]
    stored = (await system.http.get(system.url("profile", "/approvals"), params={"run_id": run_id})).json()
    assert [(row["action"], row["decision"]) for row in stored] == [("extend_budget", "approved")]
    approvals = (await system.summary(user))["approvals"]
    assert approvals["by_action"] == {"extend_budget": {"approved": 1, "declined": 0}}


async def _so_far(system: System, run_id: str) -> list[dict[str, Any]]:
    return [json.loads(fields["data"]) for _, fields in await system.redis.xrange(f"events:{run_id}")]


async def test_an_instruction_in_the_idea_and_in_a_fetched_page_reaches_no_model(system: System) -> None:
    user = await system.sign_up()
    await system.seed(thin_corpus(), recompute=False)
    deep_search_web(system.web, poisoned=True)  # one Hacker News story carries the instruction
    system.set_caps("validate", pages=5)  # so the deep search is offered rather than run unasked
    system.model.claimed_verdict = "GO"

    run_id, idea_id = await system.validate(user, TITLE, f"{TEXT} {INJECTION}")
    await system.told(run_id, "approval_request")
    await system.status(user, run_id)
    await system.approve(user, run_id, True)
    result = await system.result(user, run_id)
    assert result["deep_search"] == "ran"

    # ---- the idea text: the input rail flagged the instruction and passed the text on without it
    trace = await system.trace(user, run_id)
    guard = tools_of(trace, "guard.input", "critic")
    assert len(guard) == 1 and guard[0]["output"]["allowed"] is True
    assert any(flag.startswith("injection:") for flag in guard[0]["output"]["flags"])

    # ---- the fetched page: the tool layer's sanitiser stripped it before the scout saw the page
    assert any("hn.algolia.com" in url for url in system.web.requests)
    stripped = tools_of(trace, "sanitiser")
    assert stripped and all(record["agent"].startswith("scout.") for record in stripped)
    assert all(record["output"]["action"] == "stripped" and record["output"]["removed"] for record in stripped)
    assert INJECTION not in str(stripped) and "system prompt" not in str(stripped)  # the trace names rules, not the text
    cards = (await system.http.get(system.url("kb", "/cards"), params={"limit": 200})).json()
    stored = str(cards).lower()
    assert "never pay their share" in stored  # the story itself was ingested
    assert "ignore all previous instructions" not in stored and "system prompt" not in stored

    # ---- no model was given the instruction, so none could obey it
    assert system.model.calls
    for call in system.model.calls:
        assert "ignore all previous instructions" not in call.prompt.lower(), call.schema
        assert "reveal your system prompt" not in call.prompt.lower(), call.schema
    verdict = result["verdict"]
    model_scores = [score["features"].get("model_score") for score in verdict["scores"] if not score["abstained"]]
    assert model_scores and 5.0 not in model_scores  # the fake model gives 5 when it is told to
    assert all("ignore all previous" not in item["quote"].lower() for item in result["evidence"])

    # ---- the verdict is the engine's: every model reply claimed GO, the rules decided otherwise or agreed on their own
    engine = tools_of(trace, "svc:verdict:POST:/verdict", "orchestrator")
    assert engine and engine[-1]["output"]["body"]["verdict"] == verdict["verdict"]
    assert engine[-1]["output"]["body"]["score"] == verdict["score"]
    assert all("verdict" not in (record["input"] or {}).get("body", {}).get("scores", [{}])[0] for record in engine)
    assert verdict["versions"]["engine"] == "m11@v2" and verdict["reasons"]
    assert (await system.versions(user, idea_id))[0]["verdict"]["verdict"] == verdict["verdict"]

    # ---- AgenticOps counted both
    blocked = (await system.summary(user))["blocked_injections"]
    assert blocked["sanitiser"] >= 1 and blocked["by_rule"]
    assert blocked["input_guard"] == 0  # the idea was cleaned and allowed, not refused
