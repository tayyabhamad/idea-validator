"""Scenario 6: Discover. Ideas are proposed, debated, and each survivor gets a verdict of its own."""

from __future__ import annotations

from e2e_harness import System, corpus, tools_of

from ivcommon.schemas import DIMENSIONS

REMINDER = "Flat Bill Reminder"
NUDGE = "Invoice Nudge"
COPYCAT = "Slide Deck Cards"
ORDER = {"GO": 0, "PIVOT": 1, "NO-GO": 2, "INSUFFICIENT_EVIDENCE": 3}


async def test_discover_ranks_the_survivors_and_drops_the_idea_the_critic_found_defeated(system: System) -> None:
    user = await system.sign_up()
    await system.seed(corpus())
    system.model.ideas = [
        {"title": REMINDER, "pitch": "A web app that reminds flatmates in shared student flats about unpaid utility "
                                     "bills and keeps a record of who has paid their share."},
        {"title": NUDGE, "pitch": "A web app for freelancers that sends polite payment reminders to clients when an "
                                  "invoice is overdue."},
        {"title": COPYCAT, "pitch": "A web app for students that builds revision flashcards from the slides of a lecture."},
    ]
    rival = "StudyPal already turns lecture slides into flashcards for exam revision"
    system.model.objections = {
        COPYCAT: [{"dimension": "competition", "claim": f"{rival}."}],  # backed by evidence: defeats the idea
        REMINDER: [{"dimension": "competition", "claim": "Banks already remind every flatmate for free."}],  # not backed
    }
    system.model.supported = [rival]
    system.model.claimed_verdict = "NO-GO"

    started = await system.http.post("/discover", json={"wish": "tools for students and freelancers"}, headers=user.headers)
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    events = await system.events(user, run_id)
    result = events[-1]["data"]
    assert events[-1]["type"] == "result", events[-1]
    states = [event["data"]["state"] for event in events if event["type"] == "state"]
    assert states[:6] == ["REQUEST", "NICHES", "IDEATE", "GAP_ANALYSIS", "SKEPTIC", "CRITIC"]
    assert states[-2:] == ["VALIDATE_SURVIVORS", "RANK"]

    # ---- the idea whose objection the Critic found supported is dropped, with the reason
    assert [(entry["title"], entry["dimension"], entry["round"]) for entry in result["dropped"]] == [(COPYCAT, "competition", 1)]
    dropped = result["dropped"][0]
    assert dropped["reason"] == f"{rival}." and len(dropped["evidence_ids"]) >= 2
    lookup = await system.http.post(system.url("kb", "/cards/lookup"), json={"ids": dropped["evidence_ids"]})
    assert lookup.json()["missing"] == []
    told = [event for event in events if event["type"] == "info" and event["agent"] == "CRITIC"]
    assert len(told) == 1 and COPYCAT in told[0]["message"]

    # ---- the two survivors are ranked, each with a verdict from the engine
    ranked = result["ideas"]
    assert {idea["title"] for idea in ranked} == {REMINDER, NUDGE} and result["failed"] == []
    assert [idea["rank"] for idea in ranked] == [1, 2]
    assert ranked == sorted(ranked, key=lambda idea: (ORDER[idea["verdict"]], -(idea["score"] or 0)))
    for idea in ranked:
        card = idea["card"]
        assert card["verdict"] == idea["verdict"] and card["idea_id"] == idea["idea_id"] and card["run_id"] == run_id
        assert [score["dimension"] for score in card["scores"]] == list(DIMENSIONS)
        assert card["verdict"] != system.model.claimed_verdict or card["gates"] != {}  # decided by the rules
        cited = {evidence_id for score in card["scores"] for evidence_id in score["evidence_ids"]}
        assert cited and cited <= {item["evidence_id"] for item in idea["evidence"]}
        assert idea["reason"] and idea["pitch"]
        versions = await system.versions(user, idea["idea_id"])
        assert [v["version"] for v in versions] == [1] and versions[0]["verdict"]["verdict"] == idea["verdict"]
        assert versions[0]["title"] == idea["title"]

    # ---- the history holds the survivors as generated ideas, and nothing for the dropped one
    listed = (await system.http.get("/ideas", headers=user.headers)).json()
    assert {idea["title"] for idea in listed} == {REMINDER, NUDGE}
    assert all(idea["source"] == "generated" and idea["latest_verdict"]["verdict"] in ORDER for idea in listed)
    status = await system.status(user, run_id)
    assert status["status"] == "done" and status["result"]["ideas"] == ranked

    # ---- the trace shows who did what
    trace = await system.trace(user, run_id)
    assert tools_of(trace, "ideate", "ideator") and tools_of(trace, "gaps", "gap_analyst")
    assert tools_of(trace, "skeptic", "skeptic") and tools_of(trace, "check", "critic")
    assert len(tools_of(trace, "svc:verdict:POST:/verdict", "orchestrator")) >= 2
    summary = await system.summary(user)
    assert summary["runs"]["by_kind"]["discover"] == 1  # the seeding (kb ingestion, analyst recompute) counts as "other"
    assert sum(summary["verdicts"].values()) == 2 and summary["cost"]["per_verdict_usd"] > 0
