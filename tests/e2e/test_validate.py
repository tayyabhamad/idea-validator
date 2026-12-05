"""Scenario 1: register, profile, a seeded knowledge base, and one Validate run from the gateway to a verdict."""

from __future__ import annotations

from e2e_harness import System, corpus, tools_of

from ivcommon.schemas import DIMENSIONS

TITLE = "FlatSplit"
TEXT = (
    "A web app for university students in shared flats that tracks shared expenses, splits rent and utility bills "
    "automatically and reminds flatmates who have not paid."
)


async def test_validate_runs_from_the_gateway_to_a_stored_verdict(system: System) -> None:
    user = await system.sign_up()
    ingested = await system.seed(corpus())
    assert ingested["added"] >= 25 and ingested["merged"] >= 1  # SplitNest and Ledgerly are on two platforms each

    system.model.claimed_verdict = "NO-GO"  # every model reply carries a verdict of its own; nothing may use it
    run_id, idea_id = await system.validate(user, TITLE, TEXT)
    events = await system.events(user, run_id)
    # The page reads the result from the run's status as soon as the stream ends: it must be there by then.
    at_once = (await system.http.get(f"/runs/{run_id}", headers=user.headers)).json()
    assert at_once["status"] == "done" and at_once["result"] is not None

    # The live stream: states in order, spend with the caps, and the result last.
    states = [event["data"]["state"] for event in events if event["type"] == "state"]
    assert states[:6] == ["INTAKE", "EVIDENCE", "SCORE", "VERDICT", "CHALLENGE", "CARD"]
    spend = [event["data"] for event in events if event["type"] == "spend"]
    assert spend and {"tokens", "pages", "cost_usd", "caps"} <= spend[-1].keys()
    assert spend[-1]["cost_usd"] > 0 and spend[-1]["caps"]["cost_usd"] == 0.05
    result = events[-1]
    assert result["type"] == "result"
    card = result["data"]
    assert card["idea_id"] == idea_id and card["title"] == TITLE and card["version"] == 1
    assert card["cache_hit"] is False and card["deep_search"] == "not needed" and card["failed_scorers"] == []

    # The verdict: all six dimensions, each with evidence, decided by the verdict service's rules.
    verdict = card["verdict"]
    assert (verdict["verdict"], verdict["stability"]) == ("GO", "STABLE")
    assert [score["dimension"] for score in verdict["scores"]] == list(DIMENSIONS)
    assert all(not score["abstained"] and score["evidence_ids"] for score in verdict["scores"])
    assert verdict["gates"] == {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"}
    assert verdict["versions"] == {"engine": "m11@v2", "rubrics": "r1", "profile_weights": "w1"}

    # It is stored, and the versions list returns it.
    versions = await system.versions(user, idea_id)
    assert [version["version"] for version in versions] == [1]
    assert versions[0]["verdict"]["verdict"] == verdict["verdict"]
    assert versions[0]["verdict"]["run_id"] == run_id
    assert versions[0]["title"] == TITLE
    assert (await system.status(user, run_id))["result"]["verdict"] == verdict

    # Every cited evidence id resolves in the knowledge base, and the card carries those items.
    cited = sorted({evidence_id for score in verdict["scores"] for evidence_id in score["evidence_ids"]})
    lookup = await system.http.post(system.url("kb", "/cards/lookup"), json={"ids": cited})
    assert lookup.json()["missing"] == [] and sorted(lookup.json()["found"]) == cited
    assert set(cited) <= {item["evidence_id"] for item in card["evidence"]}

    # The trace, read through the gateway: model calls, knowledge-base searches, scorer steps, the engine's call.
    trace = await system.trace(user, run_id)
    assert all(record["run_id"] == run_id for record in trace)
    model_calls = tools_of(trace, "openrouter")
    assert model_calls and all(record["kind"] == "llm_call" for record in model_calls)
    assert sum(record["cost_usd"] for record in model_calls) > 0
    assert tools_of(trace, "search_kb", "kb")
    assert {record["input"]["dimension"] for record in tools_of(trace, "score", "scorer")} == set(DIMENSIONS)
    assert {r["tool"] for r in trace if r["agent"].startswith("validators.") and r["kind"] == "decision"} == {
        "demand_pain", "competition_differentiation", "feasibility_learning", "risk",
    }
    assert tools_of(trace, "guard.input", "critic")
    engine_calls = tools_of(trace, "svc:verdict:POST:/verdict", "orchestrator")
    assert engine_calls and engine_calls[-1]["output"]["body"]["verdict"] == verdict["verdict"]
    assert not [record for record in model_calls if record["agent"] in ("verdict", "orchestrator")]

    # AgenticOps: one verdict, and it cost something.
    summary = await system.summary(user)
    assert summary["verdicts"] == {verdict["verdict"]: 1}
    assert summary["cost"]["per_verdict_usd"] > 0 and summary["cost_per_verdict_usd"] == summary["cost"]["per_verdict_usd"]
    assert summary["runs"]["by_kind"]["validate"] == 1 and summary["runs"]["by_status"]["done"] == 1
    assert summary["cache"]["by_layer"]["kb_search"]["lookups"] > 0 and summary["cache"]["by_layer"]["llm"]["lookups"] > 0
    assert summary["fallbacks"]["scored"] == 6

    # A drift report: AgenticOps reads the knowledge base's `/stats` and the analyst's `/niches` as they really are.
    report = (await system.http.post(system.url("agentops", "/drift/run"))).json()
    assert report["errors"] == {} and report["status"] == "ok"
    assert report["kb"]["cards"] == ingested["added"] and set(report["kb"]["by_source"]) == {"github", "hn", "producthunt"}
    assert report["niches"]["count"] >= 2 and report["niches"]["coverage"] == 1.0
    assert report["verdicts"]["counts"] == {verdict["verdict"]: 1}
