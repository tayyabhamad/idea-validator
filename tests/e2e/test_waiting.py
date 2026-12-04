"""Scenarios 2, 3 and 9: a run that waits for the user (approval, clarifying questions) and the verdict cache."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from e2e_harness import System, corpus, deep_search_web, thin_corpus, tools_of

TITLE = "FlatSplit"
TEXT = (
    "A web app for university students in shared flats that tracks shared expenses, splits rent and utility bills "
    "automatically and reminds flatmates who have not paid."
)


async def _events(system: System, run_id: str) -> AsyncIterator[dict[str, Any]]:
    """The run's events so far, straight from its stream."""
    for _, fields in await system.redis.xrange(f"events:{run_id}"):
        yield json.loads(fields["data"])


async def test_thin_evidence_asks_before_a_deep_search_and_runs_it_only_when_approved(system: System) -> None:
    user = await system.sign_up()
    await system.seed(thin_corpus(), recompute=False)
    deep_search_web(system.web)
    # A run whose page budget cannot cover the deep search (12 pages): the budget guard must ask the user.
    system.set_caps("validate", pages=5)

    # ---- first run: the user declines
    run_id, idea_id = await system.validate(user, TITLE, TEXT)
    asked = await system.told(run_id, "approval_request")
    # The page shows the prompt from the run's status as soon as it hears of it.
    at_once = (await system.http.get(system.url("orchestrator", f"/runs/{run_id}"))).json()
    assert at_once["status"] == "waiting_approval" and at_once["approval"]["action"] == "deep_search"
    waiting = await system.status(user, run_id)
    assert waiting["status"] == "waiting_approval" and waiting["state"] == "WAITING_APPROVAL"
    prompt = waiting["approval"]
    assert prompt == asked["data"]
    assert prompt["action"] == "deep_search" and prompt["estimate_cost_usd"] == 0.02 and prompt["estimate_pages"] == 12
    assert "$0.02" in prompt["message"] and "12 pages" in prompt["message"]

    await system.approve(user, run_id, False)
    declined = await system.result(user, run_id)
    assert declined["deep_search"] == "declined"
    verdict = declined["verdict"]
    assert verdict["verdict"] == "INSUFFICIENT_EVIDENCE" and verdict["gates"]["evidence"] == "fail"
    assert verdict["missing"] == ["2 independent source(s) found, 3 needed", "1 platform(s) found, 2 needed"]
    assert verdict["score"] is None and verdict["what_would_make_go"][0]["kind"] == "evidence"
    assert system.mesh.count("scouts", "POST", "/scout") == 0 and system.web.requests == []
    assert (await system.versions(user, idea_id))[0]["verdict"]["verdict"] == "INSUFFICIENT_EVIDENCE"

    # ---- second run of the same idea: the user approves
    again = await system.http.post("/validate", json={"idea_id": idea_id}, headers=user.headers)
    assert again.status_code == 200, again.text
    second = again.json()["run_id"]
    waiting = await system.status(user, second)
    assert waiting["status"] == "waiting_approval", "a verdict the user got by declining must not come back from the cache"
    await system.approve(user, second, True)
    approved = await system.result(user, second)
    assert approved["deep_search"] == "ran" and approved["cache_hit"] is False
    assert approved["verdict"]["gates"]["evidence"] == "pass"
    assert approved["verdict"]["verdict"] in ("GO", "PIVOT", "NO-GO")

    # The scouts fetched through the tool layer, pushed what they found to kb, and kb ingested it.
    trace = await system.trace(user, second)
    fetches = tools_of(trace, "fetch")
    assert {record["agent"] for record in fetches} == {"scout.hn", "scout.github"}
    assert any("hn.algolia.com" in url for url in system.web.requests)
    assert any("api.github.com" in url for url in system.web.requests)
    assert tools_of(trace, "kb.raw") and system.mesh.count("kb", "POST", "/ingest/run") >= 2
    sources = {item["source"] for item in approved["evidence"]}
    assert {"hn", "github"} <= sources
    budget = (await system.status(user, second))["spend"]
    assert 0 < budget["pages"] <= 12 and budget["caps"]["pages"] == 20  # 5, plus the 15 the approval added

    # Both decisions are on record, once each, and AgenticOps counted them.
    decisions = []
    for run in (run_id, second):
        stored = (await system.http.get(system.url("profile", "/approvals"), params={"run_id": run})).json()
        decisions.append([(row["action"], row["decision"]) for row in stored])
    assert decisions == [[("deep_search", "declined")], [("deep_search", "approved")]]
    summary = await system.summary(user)
    assert summary["cache"]["by_layer"]["fetch"]["lookups"] == len(fetches)  # the scouts' fetch records were read
    approvals = summary["approvals"]
    assert (approvals["requested"], approvals["approved"], approvals["declined"]) == (2, 1, 1)
    assert approvals["by_action"] == {"deep_search": {"approved": 1, "declined": 1}}


async def test_an_idea_without_a_target_user_gets_a_question_and_the_answer_resumes_the_run(system: System) -> None:
    user = await system.sign_up()
    await system.seed(corpus())
    vague = "A browser extension that summarises long articles and saves the highlights to a reading list automatically."

    run_id, idea_id = await system.validate(user, "Article Digest", vague)
    asked = await system.told(run_id, "question")
    at_once = (await system.http.get(system.url("orchestrator", f"/runs/{run_id}"))).json()
    assert at_once["status"] == "waiting_answer" and [q["id"] for q in at_once["questions"]] == ["target_user"]

    waiting = await system.status(user, run_id)
    assert waiting["status"] == "waiting_answer"
    assert [question["id"] for question in waiting["questions"]] == ["target_user"]
    question = waiting["questions"][0]
    assert question == asked["data"]
    assert question["text"] == "For this idea, what is the target user?"  # worded by the model, through tools /llm
    assert "demand_pain" in question["why"]
    assert len(system.model.of("QuestionsOut")) == 1 and system.model.of("ScoreOutput") == []

    wrong = await system.http.post(f"/runs/{run_id}/answer", json={"answers": {"scope": "x"}}, headers=user.headers)
    assert wrong.status_code == 422
    await system.answer(user, run_id, {"target_user": "University students who read long papers for coursework."})
    result = await system.result(user, run_id)
    assert result["idea_id"] == idea_id and len(result["verdict"]["scores"]) == 6

    # The answer became part of what was scored, and the exchange is stored with the idea.
    scored = system.model.of("ScoreOutput")
    assert scored and all("University students who read long papers" in call.user for call in scored)
    turns = (await system.http.get(system.url("profile", f"/conversations/{idea_id}"))).json()["turns"]
    assert [(turn["role"], turn["question_id"]) for turn in turns] == [("assistant", "target_user"), ("user", "target_user")]
    assert turns[0]["text"] == question["text"]
    events = await system.events(user, run_id)
    assert [event["type"] for event in events if event["type"] in ("question", "result")] == ["question", "result"]


async def test_a_second_identical_validate_is_served_from_the_verdict_cache(system: System) -> None:
    user = await system.sign_up()
    await system.seed(corpus())

    first_run, first_idea = await system.validate(user, TITLE, TEXT)
    first = await system.result(user, first_run)
    assert first["cache_hit"] is False
    calls_before = len(system.model.calls)

    second_run, second_idea = await system.validate(user, TITLE, TEXT)
    events = await system.events(user, second_run)
    second = events[-1]["data"]

    assert second_idea != first_idea  # a new idea with the same words
    assert second["cache_hit"] is True and "served from the cache" in second["message"]
    hits = [event for event in events if event["type"] == "info" and event["agent"] == "INTAKE"]
    assert len(hits) == 1 and hits[0]["data"] == {"cache_hit": True} and hits[0]["message"].startswith("Cache hit")
    assert [event["data"]["state"] for event in events if event["type"] == "state"] == ["INTAKE", "CARD"]
    assert len(system.model.calls) == calls_before  # nothing was scored again
    for field in ("verdict", "stability", "score", "confidence", "scores", "gates"):
        assert second["verdict"][field] == first["verdict"][field]
    assert second["verdict"]["idea_id"] == second_idea and second["verdict"]["run_id"] == second_run
    assert second["evidence"] == first["evidence"]
    assert (await system.versions(user, second_idea))[0]["verdict"]["run_id"] == second_run

    # AgenticOps saw one lookup that missed and one that hit, and the cached verdict cost nothing.
    summary = await system.summary(user)
    assert summary["cache"]["by_layer"]["verdict"] == {"hits": 1, "lookups": 2, "rate": 0.5}
    assert summary["verdicts"] == {first["verdict"]["verdict"]: 2}
    costs = {run["run_id"]: run["cost"] for run in summary["recent_runs"]}
    assert costs[first_run] > 0 and costs[second_run] == 0

    # A changed profile is a different question: the cache is not used.
    saved = await system.http.put("/profile", json={"hours_per_week": 12}, headers=user.headers)
    assert saved.status_code == 200
    third_run, _ = await system.validate(user, TITLE, TEXT)
    await system.told(third_run, "state", "EVIDENCE")  # past INTAKE without a hit: the run goes on to do the work
    so_far = [event async for event in _events(system, third_run)]
    assert not [event for event in so_far if event["type"] == "info" and event["agent"] == "INTAKE"]
