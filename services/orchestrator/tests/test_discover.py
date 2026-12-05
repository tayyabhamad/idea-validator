"""The Discover workflow against faked services: the debate rounds, dropping defeated ideas,
validating the survivors with bounded parallelism, and the ranking."""

from __future__ import annotations

from typing import Any

from iv_orchestrator.discover import (
    idea_text,
    is_defeating,
    rank_ideas,
    same_idea,
    spread_gaps,
    unique_refs,
    variety_niches,
)

from ivcommon.schemas import Gap, GeneratedIdea, Niche

World = Any  # the `world` fixture from conftest.py


def generated(ref: str, title: str) -> dict[str, Any]:
    return {
        "ref": ref, "title": title, "pitch": f"{title} for its users.",
        "target_user": f"{title.lower()} users", "core_features": ["tracking", "reminders"], "niche_id": "n1",
        "gap_evidence_ids": ["card_g#c0"], "est_hours": 60,
    }


def objection(ref: str, dimension: str, claim: str, evidence: int = 2, **extra: Any) -> dict[str, Any]:
    return {"ref": ref, "dimension": dimension, "claim": claim,
            "evidence_ids": [f"card_{ref}{n}#c0" for n in range(evidence)], **extra}


# --------------------------------------------------------------------------- the debate


async def test_an_idea_defeated_with_evidence_is_dropped_and_the_reason_feeds_the_next_round(world: World) -> None:
    world.ideate_rounds = [
        [generated("i1", "Bill splitter"), generated("i2", "Note sharer"), generated("i3", "Gym buddy")],
        [generated("i4", "Lab booking"), generated("i5", "Book swap")],
    ]
    world.debate_objections = {
        "i2": [objection("i2", "competition", "Five free note apps already cover this")],  # supported, defeating
        "i1": [objection("i1", "demand_pain", "Nobody complains about this")],  # defeating, but not supported
        "i3": [objection("i3", "differentiation", "Looks like every other app")],  # supported, not defeating
    }
    world.supported = {"Five free note apps already cover this", "Looks like every other app"}

    status = await world.run("discover", {"wish": "tools for student life"})

    assert status.status == "done"
    assert [entry["title"] for entry in status.result["dropped"]] == ["Note sharer"]
    dropped = status.result["dropped"][0]
    assert dropped["reason"] == "Five free note apps already cover this" and dropped["round"] == 1
    assert dropped["dimension"] == "competition" and len(dropped["evidence_ids"]) == 2
    titles = {idea["title"] for idea in status.result["ideas"]}
    assert titles == {"Bill splitter", "Gym buddy", "Lab booking", "Book swap"}  # the defeated idea is not validated
    second_round = world.ideate_requests[1]
    assert second_round["round"] == 2
    assert second_round["dropped_reasons"] == ["Note sharer: Five free note apps already cover this"]
    assert [idea["ref"] for idea in second_round["previous"]] == ["i1", "i3"]
    assert any("dropped \"Note sharer\"" in event.message for event in world.tracer.of("info"))


async def test_the_debate_stops_after_the_maximum_number_of_rounds(world: World) -> None:
    # One survivor per round is never enough (4 are wanted), so only the round limit stops the debate.
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}")] for n in range(1, 6)]

    status = await world.run("discover", {})

    assert status.status == "done" and status.result["rounds"] == 3  # debate.max_rounds
    assert len(world.ideate_requests) == 3 and [r["round"] for r in world.ideate_requests] == [1, 2, 3]
    assert [idea["title"] for idea in status.result["ideas"]] == ["Idea 1", "Idea 2", "Idea 3"]
    states = world.tracer.states()
    assert states.count("IDEATE") == 3 and states.count("CRITIC") == 3
    assert states[-2:] == ["VALIDATE_SURVIVORS", "RANK"] and states[:2] == ["REQUEST", "NICHES"]
    assert world.step("run_1", "IDEATE.r3") is not None and world.step("run_1", "IDEATE.r4") is None


async def test_the_debate_stops_early_when_enough_ideas_survive(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 6)]]  # five survive round one

    status = await world.run("discover", {"wish": "anything"})

    assert len(world.ideate_requests) == 1 and status.result["rounds"] == 1
    assert len(status.result["ideas"]) == 4  # debate.max_survivors go on to validation


async def test_a_debate_with_no_survivor_ends_with_an_empty_ranking(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Scraper {n}")] for n in (1, 2, 3)]
    world.debate_objections = {
        f"i{n}": [objection(f"i{n}", "risk", "Scrapes private data", fatal=True, evidence=1)] for n in (1, 2, 3)
    }
    world.supported = {"Scrapes private data"}

    status = await world.run("discover", {})

    assert status.status == "done" and status.result["ideas"] == []
    assert "No idea survived" in status.result["message"] and len(status.result["dropped"]) == 3
    assert world.count("POST", "/verdict$") == 0


# --------------------------------------------------------------------------- validating the survivors


async def test_survivors_are_stored_as_generated_ideas_and_validated(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]

    status = await world.run("discover", {"wish": "student life"})

    created = world.sent("POST", "/ideas$")
    assert len(created) == 4 and {idea["source"] for idea in created} == {"generated"}
    assert all(idea["user_id"] == "u_1" and f"Target user: {idea['title'].lower()} users." in idea["text"] for idea in created)
    assert len(world.verdicts) == 4 and sum(world.scorer_calls.values()) == 16
    assert world.count("POST", "/guard/input") == 1  # the wish; survivors skip INTAKE (Validate steps 2 to 6)
    first = status.result["ideas"][0]
    assert first["idea_id"].startswith("idea_g") and first["card"]["idea_id"] == first["idea_id"]
    assert first["evidence"] and first["reason"]
    for name in ("idea.i1.CREATE", "idea.i1.EVIDENCE", "idea.i1.SCORE.risk", "idea.i1.VERDICT", "idea.i1.CHALLENGE"):
        assert world.step("run_1", name) is not None, name


async def test_survivors_are_validated_with_bounded_parallelism(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]

    await world.run("discover", {})

    assert world.max_searches_in_flight == 2  # limits.parallel_validations
    assert world.max_in_flight <= 8  # two validations, four scorers each


async def test_ideas_are_ranked_by_verdict_then_score(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]
    # Objections the Critic accepts in each idea's own challenge step give the ideas different scores.
    world.objections_by_title = {
        "Idea 2": [objection("x", "feasibility", "Too much scope"), objection("x", "risk", "Too risky")],
        "Idea 3": [objection("x", "feasibility", "Too much scope")],
    }
    world.supported = {"Too much scope", "Too risky"}

    status = await world.run("discover", {})

    ranked = status.result["ideas"]
    assert [idea["rank"] for idea in ranked] == [1, 2, 3, 4]
    scores = [idea["score"] for idea in ranked]
    assert scores == sorted(scores, reverse=True) and scores[0] > scores[-1]
    assert [idea["title"] for idea in ranked[-2:]] == ["Idea 3", "Idea 2"]
    assert all(idea["verdict"] == idea["card"]["verdict"] for idea in ranked)


async def test_a_thin_survivor_asks_for_a_deep_search_and_the_rest_is_kept(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]
    world.evidence = world.evidence[:2]
    world.guard_budget = "ask"

    status = await world.run("discover", {})

    assert status.status == "waiting_approval" and status.approval.action == "deep_search"
    assert "Idea" in status.approval.message
    while status.status == "waiting_approval":
        await world.rt.approve("run_1", False)
        status = await world.rt.wait("run_1")

    assert status.status == "done" and len(status.result["ideas"]) == 4
    assert len(world.sent("POST", "/ideas$")) == 4  # continuing did not create any idea twice
    assert len(world.approvals) == 4 and {a["decision"] for a in world.approvals} == {"declined"}


async def test_a_failed_validation_is_reported_and_never_ranked(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]
    world.verdict_failures_left = 1  # the Verdict Engine fails for the first survivor only

    status = await world.run("discover", {})

    assert status.status == "done"
    assert len(status.result["ideas"]) == 3 and len(status.result["failed"]) == 1
    assert "engine crashed" in status.result["failed"][0]["error"]
    assert all(idea["card"] for idea in status.result["ideas"])  # an idea with no verdict is never ranked


async def test_discover_fails_when_no_survivor_can_be_validated(world: World) -> None:
    world.ideate_rounds = [[generated(f"i{n}", f"Idea {n}") for n in range(1, 5)]]
    world.verdict_fails = True

    status = await world.run("discover", {})

    assert status.status == "failed" and "no survivor could be validated" in status.error


# --------------------------------------------------------------------------- pure helpers


def test_a_fatal_mark_from_the_skeptic_decides() -> None:
    assert is_defeating({"dimension": "learning", "evidence_ids": ["a#c0"], "fatal": True}) is True
    assert is_defeating({"dimension": "risk", "evidence_ids": ["a#c0", "b#c0"], "fatal": False}) is False


def test_without_a_mark_only_demand_competition_or_risk_with_strong_evidence_defeat() -> None:
    assert is_defeating({"dimension": "competition", "evidence_ids": ["a#c0", "b#c0"]}) is True
    assert is_defeating({"dimension": "demand_pain", "evidence_ids": ["a#c0", "b#c0", "c#c0"]}) is True
    assert is_defeating({"dimension": "risk", "evidence_ids": ["a#c0"]}) is False  # one item is not strong evidence
    assert is_defeating({"dimension": "differentiation", "evidence_ids": ["a#c0", "b#c0"]}) is False
    assert is_defeating({"dimension": "feasibility", "evidence_ids": ["a#c0", "b#c0"]}) is False


def card(label: str, score_value: float | None, **extra: Any) -> dict[str, Any]:
    return {"idea_id": "x", "verdict": label, "stability": "STABLE", "score": score_value, **extra}


def test_ranking_orders_by_verdict_then_score_and_leaves_failures_out() -> None:
    validated = [
        {"ref": "a", "idea_id": "ia", "title": "A", "verdict": card("NO-GO", 30.0, reasons=["Feasibility gate failed"])},
        {"ref": "b", "idea_id": "ib", "title": "B", "verdict": card("GO", 71.0)},
        {"ref": "c", "idea_id": "ic", "title": "C", "verdict": card("INSUFFICIENT_EVIDENCE", None)},
        {"ref": "d", "idea_id": "id", "title": "D", "verdict": card("PIVOT", 68.0, weakest_dimension="risk")},
        {"ref": "e", "idea_id": "ie", "title": "E", "verdict": card("GO", 82.0)},
        {"ref": "f", "title": "F", "error": "ServiceError: 599"},
        {"ref": "g", "idea_id": "ig", "title": "G", "verdict": card("PIVOT", 55.0)},
    ]

    ranked, failed = rank_ideas(validated)

    assert [idea["title"] for idea in ranked] == ["E", "B", "D", "G", "A", "C"]
    assert [idea["rank"] for idea in ranked] == [1, 2, 3, 4, 5, 6]
    assert ranked[0]["verdict"] == "GO" and ranked[0]["reason"] == "Scores 82 of 100 and passes every gate."
    assert ranked[2]["reason"] == "Close, but weakest on risk." and ranked[4]["reason"] == "Feasibility gate failed"
    assert failed == [{"ref": "f", "title": "F", "error": "ServiceError: 599"}]


def test_refs_stay_unique_across_rounds() -> None:
    ideas = [GeneratedIdea(ref="i1", title="A", pitch="p"), GeneratedIdea(ref="i2", title="B", pitch="p"),
             GeneratedIdea(ref="", title="C", pitch="p")]

    fixed = unique_refs(ideas, taken={"i1"}, round_no=2)

    assert [idea.ref for idea in fixed] == ["r2i1", "i2", "r2i3"]


def test_a_generated_idea_becomes_scoreable_text() -> None:
    idea = GeneratedIdea(ref="i1", title="T", pitch="Splits bills.", target_user="flatmates",
                         core_features=["split", "remind"], est_hours=40)
    # No "Estimated build effort": the Ideator's guess would contradict the feasibility estimate.
    assert idea_text(idea) == "Splits bills. Target user: flatmates. Core features: split; remind."


def test_evidence_references_are_left_out_of_the_idea_text() -> None:
    idea = GeneratedIdea(ref="i1", title="T", pitch="Splits bills.",
                         complaints=["Flatmates forget who paid [card_da0cb853#c2]", "No reminders [card_b9#c13]"])
    assert idea_text(idea) == "Splits bills. Complaints it answers: Flatmates forget who paid; No reminders."


# --------------------------------------------------------------------------- variety


def niche(niche_id: str) -> Niche:
    return Niche(id=niche_id, name=niche_id)


def test_variety_niches_skip_the_matched_ones_and_depend_on_the_run() -> None:
    everything = [niche(f"n{number}") for number in range(1, 21)]
    matched = everything[:3]

    first = variety_niches(everything, matched, "run_a")

    assert len(first) == 3 and not {n.id for n in first} & {"n1", "n2", "n3"}
    assert [n.id for n in variety_niches(everything, matched, "run_a")] == [n.id for n in first]  # repeatable
    others = {tuple(n.id for n in variety_niches(everything, matched, f"run_{i}")) for i in range(8)}
    assert len(others) > 1  # other runs pick other niches


def test_gaps_are_taken_in_turns_per_niche() -> None:
    gaps = [Gap(id=f"{n}g{i}", niche_id=n, description="d") for n, count in (("a", 3), ("b", 2), ("c", 1)) for i in range(count)]

    spread = spread_gaps(gaps, ["a", "b", "c"], limit=4)

    assert [gap.id for gap in spread] == ["ag0", "bg0", "cg0", "ag1"]


async def test_discover_adds_niches_from_other_fields_by_default(world: World) -> None:
    world.ideate_rounds = [[generated("i1", "Bill splitter"), generated("i2", "Gym buddy")]]

    status = await world.run("discover", {"wish": "tools for student life"})

    assert status.status == "done"
    request = world.ideate_requests[0]
    variety = request["variety_niche_ids"]
    assert len(variety) == 3 and "n1" not in variety
    assert [n["id"] for n in request["niches"]] == ["n1", *variety]
    assert world.count("GET", r"/niches$") == 1


async def test_discover_can_stay_with_the_matched_niches(world: World) -> None:
    world.ideate_rounds = [[generated("i1", "Bill splitter"), generated("i2", "Gym buddy")]]

    status = await world.run("discover", {"wish": "tools for student life", "explore": False})

    assert status.status == "done"
    request = world.ideate_requests[0]
    assert request["variety_niche_ids"] == [] and [n["id"] for n in request["niches"]] == ["n1"]
    assert world.count("GET", r"/niches$") == 0


# --------------------------------------------------------------------------- repeats and card reasons

COACH_A = GeneratedIdea(
    ref="i2", title="Coach Progress Report Generator", target_user="personal trainers",
    pitch="A tool for personal trainers that takes workout log exports and produces weekly client progress summaries "
          "and drafted check-in messages. Fitness apps focus on the athlete.",
)
COACH_B = GeneratedIdea(
    ref="r2i1", title="Fitness Log Summariser for Coaches", target_user="personal trainers",
    pitch="A tool where personal trainers paste workout logs or upload exports and get weekly progress summaries and "
          "client messages drafted automatically. Coaches rebuild reports by hand.",
)
SHOP = GeneratedIdea(
    ref="i4", title="Support Ticket Triage Assistant for Small Shops", target_user="owners of small online shops",
    pitch="A helpdesk inbox that drafts replies, tags urgency and routes tickets for owners of small online businesses.",
)


def test_the_same_idea_in_other_words_is_recognised() -> None:
    assert same_idea(COACH_A, COACH_B)  # the two from a live run on 5 December
    assert not same_idea(COACH_A, SHOP)
    pdf = GeneratedIdea(ref="i1", title="Private PDF Question Answering for Students", target_user="students and teachers",
                        pitch="A study tool where students upload lecture PDFs and get answers with page-level citations.")
    assert not same_idea(pdf, SHOP) and not same_idea(pdf, COACH_A)


async def test_a_repeat_from_a_later_round_is_dropped_before_validation(world: World) -> None:
    first = COACH_A.model_dump() | {"niche_id": "n1", "gap_evidence_ids": ["card_g#c0"], "est_hours": 60}
    repeat = COACH_B.model_dump() | {"ref": "j1", "niche_id": "n1", "gap_evidence_ids": ["card_g#c0"], "est_hours": 60}
    world.ideate_rounds = [[first], [repeat, generated("j2", "Lab booking")]]

    status = await world.run("discover", {"wish": "fitness"})

    assert status.status == "done"
    dropped = {entry["title"]: entry for entry in status.result["dropped"]}
    assert dropped["Fitness Log Summariser for Coaches"]["reason"] == 'repeats "Coach Progress Report Generator"'
    titles = [idea["title"] for idea in status.result["ideas"]]
    assert "Fitness Log Summariser for Coaches" not in titles and "Coach Progress Report Generator" in titles
    assert world.count("POST", r"/ideas$") == len(titles)  # the repeat was never stored or validated


def test_the_card_reason_is_the_one_that_decided_the_verdict() -> None:
    passed = ["All four gates passed.", "Weighted score 72.5 of 100 using the course project weights."]
    go = card("GO", 72.5, weakest_dimension="learning",
              reasons=[*passed, "Score is at or above the GO line (70) and no score is below the floor (1.5)."])
    pivot = card("PIVOT", 66.5, weakest_dimension="competition",
                 reasons=[*passed, "Score is between the NO-GO line (50) and the GO line (70). Weakest dimension: competition."])
    gate = card("NO-GO", None, reasons=["Feasibility gate failed: about 400 hours of work against 360 available."])
    ranked, _ = rank_ideas([
        {"ref": r, "idea_id": r, "title": r, "verdict": v} for r, v in (("go", go), ("pivot", pivot), ("gate", gate))
    ])
    reasons = {idea["title"]: idea["reason"] for idea in ranked}
    assert reasons["go"] == ("72.5 of 100. Score is at or above the GO line (70) and no score is below the floor (1.5). "
                             "Weakest: learning and portfolio value.")
    assert reasons["pivot"].startswith("66.5 of 100. Score is between the NO-GO line (50)")
    assert reasons["gate"].startswith("Feasibility gate failed: about 400 hours")
