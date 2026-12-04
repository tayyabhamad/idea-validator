"""Scenarios 4 and 5: the two runs that start from a stored verdict, what-if and challenge."""

from __future__ import annotations

from typing import Any

from e2e_harness import INJECTION, System, User, corpus

TITLE = "FlatSplit"
TEXT = (
    "A web app for university students in shared flats that tracks shared expenses, splits rent and utility bills "
    "automatically and reminds flatmates who have not paid."
)
MOBILE = " It also ships as a native mobile app for iOS and Android."


async def start(system: System, user: User, path: str, body: dict[str, Any]) -> str:
    response = await system.http.post(path, json=body, headers=user.headers)
    assert response.status_code == 200, response.text
    return str(response.json()["run_id"])


async def stored_step(system: System, run_id: str, name: str) -> dict[str, Any]:
    response = await system.http.get(system.url("profile", f"/runs/{run_id}/steps/{name}"))
    assert response.status_code == 200, f"{name} of {run_id}: {response.text}"
    return dict(response.json())


async def test_what_if_applies_an_option_as_the_next_version_and_reuses_what_did_not_change(system: System) -> None:
    user = await system.sign_up(hours_per_week=8, weeks_available=10)  # 80 hours in all
    await system.seed(corpus())

    # ---- version 1: too much work for the time there is. The idea as typed also carries an instruction.
    typed = f"{TEXT}{MOBILE} {INJECTION}"
    first_run, idea_id = await system.validate(user, TITLE, typed)
    first = (await system.result(user, first_run))["verdict"]
    assert first["verdict"] == "NO-GO" and first["gates"]["feasibility"] == "fail"
    options = first["what_would_make_go"]
    assert [option["kind"] for option in options] == ["hours", "hours"]
    assert options[0]["change"].startswith("Cut scope") and "per person per week" in options[1]["change"]

    # ---- what-if 1: the first option. It changes the idea itself, so the model rewrites the text.
    system.model.rewrite = lambda text: text.replace(MOBILE, "")
    second_run = await start(system, user, f"/ideas/{idea_id}/whatif", {"option_index": 0})
    events = await system.events(user, second_run)
    states = [event["data"]["state"] for event in events if event["type"] == "state"]
    assert states == ["APPLY_CHANGE", "INTAKE", "EVIDENCE", "SCORE", "VERDICT", "CHALLENGE", "CARD"]
    second = events[-1]["data"]
    assert events[-1]["type"] == "result" and second["idea_id"] == idea_id and second["version"] == 2
    rewrites = system.model.of("RewriteOut")
    assert len(rewrites) == 1 and options[0]["change"] in rewrites[0].user
    # The idea is stored as typed, but the model that rewrites it gets it from the input rail, without the instruction.
    assert MOBILE.strip() in rewrites[0].user and "ignore all previous instructions" not in rewrites[0].prompt.lower()
    assert second["verdict"]["version"] == 2 and second["verdict"]["run_id"] == second_run
    assert second["verdict"]["gates"]["feasibility"] == "pass" and second["verdict"]["verdict"] != "NO-GO"
    assert second["reused_steps"] == []  # other words: every step is rightly done again

    # The orchestrator created version 2 in profile; the gateway lists both, each with its own verdict.
    versions = await system.versions(user, idea_id)
    assert [(v["version"], v["verdict"]["verdict"], v["verdict"]["run_id"]) for v in versions] == [
        (1, "NO-GO", first_run), (2, second["verdict"]["verdict"], second_run),
    ]
    rewritten = versions[1]["text"]
    assert versions[0]["text"] == typed and rewritten.startswith(TEXT) and MOBILE.strip() not in rewritten
    assert "ignore all previous instructions" not in rewritten.lower()  # version 2 is the cleaned text, rewritten
    assert versions[1]["change_note"] == options[0]["change"] and versions[1]["title"] == TITLE
    assert system.mesh.count("profile", "POST", rf"/ideas/{idea_id}/versions$") == 1

    # ---- what-if 2: more hours a week. The idea is the same, so only what reads the hours runs again.
    scored_before = len(system.model.of("ScoreOutput"))
    third_run = await start(system, user, f"/ideas/{idea_id}/whatif", {"hours_per_week": 12})
    events = await system.events(user, third_run)
    third = events[-1]["data"]
    assert events[-1]["type"] == "result" and third["version"] == 3
    unchanged = ["EVIDENCE", "SCORE.competition_differentiation", "SCORE.demand_pain", "SCORE.risk"]
    assert set(unchanged) <= set(third["reused_steps"])
    assert "SCORE.feasibility_learning" not in third["reused_steps"] and "VERDICT" not in third["reused_steps"]
    reused = {event["agent"] for event in events if event["type"] == "agent_end" and event["data"].get("reused")}
    assert reused == set(third["reused_steps"])
    # The stored steps say the same: same input hash and output as in the run this one builds on.
    for name in unchanged:
        mine, base = await stored_step(system, third_run, name), await stored_step(system, second_run, name)
        assert mine["input_hash"] == base["input_hash"] and mine["output"] == base["output"]
    again = await stored_step(system, third_run, "SCORE.feasibility_learning")
    assert again["input_hash"] != (await stored_step(system, second_run, "SCORE.feasibility_learning"))["input_hash"]
    # Only feasibility and learning went to the scoring model again.
    assert len(system.model.of("ScoreOutput")) - scored_before == 2

    versions = await system.versions(user, idea_id)
    assert [v["version"] for v in versions] == [1, 2, 3] and versions[2]["text"] == versions[1]["text"]
    assert versions[2]["verdict"]["run_id"] == third_run and len(versions[2]["verdict"]["scores"]) == 6
    hours = [
        next(score for score in v["verdict"]["scores"] if score["dimension"] == "feasibility")["features"]["total_hours"]
        for v in versions
    ]
    assert hours == [80.0, 80.0, 120.0]  # 12 h a week for 10 weeks, for this version only
    assert versions[2]["verdict"]["score"] > versions[1]["verdict"]["score"]
    # The stored profile was not changed by the what-if.
    assert (await system.http.get("/profile", headers=user.headers)).json()["hours_per_week"] == 8

    # A what-if needs a verdict to start from, and an option the verdict really offers.
    out_of_range = await system.http.post(f"/ideas/{idea_id}/whatif", json={"option_index": 9}, headers=user.headers)
    assert out_of_range.status_code == 422


async def test_challenge_on_one_dimension_marks_the_claim_and_updates_the_verdict(system: System) -> None:
    user = await system.sign_up()
    await system.seed(corpus())
    run_id, idea_id = await system.validate(user, TITLE, TEXT)
    before = (await system.result(user, run_id))["verdict"]
    score_before = {score["dimension"]: score["score"] for score in before["scores"]}

    # ---- an objection the evidence supports: the claim is removed and the verdict recomputed
    rival = "SplitNest already splits rent and utility bills for students in shared flats"
    system.model.objections = {TITLE: [
        {"dimension": "competition", "claim": f"{rival}."},
        {"dimension": "competition", "claim": "Every student already uses a perfect free app for this."},
    ]}
    system.model.supported = [rival]
    mine = "There is room next to the existing apps."
    challenge_run = await start(system, user, f"/ideas/{idea_id}/challenge", {"dimension": "competition", "claim": mine})
    events = await system.events(user, challenge_run)
    states = [event["data"]["state"] for event in events if event["type"] == "state"]
    assert states == ["LOAD_VERDICT", "CHALLENGE", "CARD"]
    result = events[-1]["data"]
    assert events[-1]["type"] == "result" and result["dimension"] == "competition"
    assert [(claim["dimension"], claim["text"], claim["supported"]) for claim in result["claims"]] == [
        ("competition", mine, False),
    ]
    assert result["removed"] == result["claims"] and result["defended"] == []
    assert result["claims"][0]["reason"].startswith("Removed.") and rival in result["claims"][0]["reason"]
    challenge = result["challenge"]
    assert [entry["claim"] for entry in challenge["accepted"]] == [f"{rival}."]
    assert len(challenge["discarded"]) == 1 and challenge["skipped"] == ""
    assert [(a["dimension"], a["accepted_objections"]) for a in challenge["adjustments"]] == [("competition", 1)]
    # The Critic judged each objection against the evidence it cites, and the engine did the arithmetic.
    judged = system.model.of("JudgeOutput")
    assert len(judged) == 2 and system.model.of("SkepticOutput")
    after = result["verdict"]
    score_after = {score["dimension"]: score["score"] for score in after["scores"]}
    assert score_after["competition"] == score_before["competition"] - 0.5
    assert {d: s for d, s in score_after.items() if d != "competition"} == {
        d: s for d, s in score_before.items() if d != "competition"
    }
    assert after["score"] < before["score"] and after["version"] == 1 and after["run_id"] == challenge_run
    assert after["verdict"] != system.model.claimed_verdict or after["score"] >= 70  # the label follows the score
    versions = await system.versions(user, idea_id)
    assert [v["version"] for v in versions] == [1] and versions[0]["verdict"]["run_id"] == challenge_run
    assert versions[0]["verdict"]["score"] == after["score"]

    # ---- an objection nothing supports: the claim is defended and the verdict stands
    system.model.objections = {TITLE: [{"dimension": "demand_pain", "claim": "Students do not care about unpaid bills."}]}
    system.model.supported = []
    second_run = await start(system, user, f"/ideas/{idea_id}/challenge", {"dimension": "demand_pain"})
    second = await system.result(user, second_run)
    assert [(claim["dimension"], claim["supported"]) for claim in second["claims"]] == [("demand_pain", True)]
    assert second["defended"] == second["claims"] and second["removed"] == []
    assert second["claims"][0]["reason"].startswith("Defended.") and second["claims"][0]["evidence_ids"]
    assert second["verdict"]["score"] == after["score"] and second["verdict"]["verdict"] == after["verdict"]
    assert second["challenge"]["accepted"] == [] and len(second["challenge"]["discarded"]) == 1

    # An unknown dimension is refused at the door.
    bad = await system.http.post(f"/ideas/{idea_id}/challenge", json={"dimension": "charm"}, headers=user.headers)
    assert bad.status_code == 422
