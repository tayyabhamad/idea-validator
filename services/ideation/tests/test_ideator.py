"""Ideator: the rules it must keep are enforced in code, whatever the model answers."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi.testclient import TestClient
from iv_ideation.ideator import copy_of
from iv_ideation.main import app
from iv_ideation.text import name_similarity

from ivcommon.schemas import EvidenceItem, GeneratedIdea

client = TestClient(app)

PROFILE = {"user_id": "u1", "skills": ["python", "react"], "interests": ["freelancing"], "goal": "portfolio",
           "hours_per_week": 10, "weeks_available": 10, "team_size": 1}  # 100 hours in total
NICHES = [
    {"id": "n1", "name": "Freelance Invoicing", "size": 30, "trend_label": "rising", "top_terms": ["invoice", "billing"]},
    {"id": "n2", "name": "Meal Planning", "size": 13, "trend_label": "flat", "top_terms": ["recipe", "grocery"]},
]
GAPS = [
    {"id": "n1-g1", "niche_id": "n1", "niche_name": "Freelance Invoicing", "description": "4 complaints about late reminders",
     "evidence_ids": ["c1#c0", "c2#c0"], "complaint_count": 4, "supply_count": 1, "score": 2.0},
    {"id": "n2-g1", "niche_id": "n2", "niche_name": "Meal Planning", "description": "3 complaints about ads",
     "evidence_ids": ["c3#c0"], "complaint_count": 3, "supply_count": 0, "score": 3.0},
]
TRELLO = "A kanban board that helps teams organise tasks into lists and cards and track project progress together"


def draft(title: str, **overrides: Any) -> dict[str, Any]:
    return {
        "title": title, "pitch": f"{title} chases late invoices for solo freelancers with polite automatic reminders.",
        "target_user": "solo freelancers", "core_features": ["reminders", "templates", "status page"],
        "niche_id": "n1", "gap_evidence_ids": ["c1#c0"], "est_hours": 60, **overrides,
    }


def request(**overrides: Any) -> dict[str, Any]:
    return {"run_id": "run_7", "profile": PROFILE, "niches": NICHES, "gaps": GAPS, "wish": "something for freelancers",
            "n": 5, "round": 1, "parent_step": 3, **overrides}


def unrelated_products(_: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"evidence_id": "p9#c0", "card_id": "p9", "quote": "A CRM for zebra breeders.", "source": "yc",
             "url": "https://example.org/p9", "card_name": "Zebra CRM", "kind": "product"}]


def ideate(upstreams: Any, drafts: list[dict[str, Any]], **overrides: Any) -> list[dict[str, Any]]:
    upstreams.llm(lambda _: {"ideas": drafts})
    response = client.post("/ideate", json=request(**overrides))
    assert response.status_code == 200, response.text
    return list(response.json()["ideas"])


def test_health_and_ready() -> None:
    assert client.get("/health").json() == {"status": "ok", "service": "ideation"}
    assert client.get("/ready").status_code == 200  # all four prompt files load


def test_a_good_idea_is_returned_with_its_gap_evidence(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    ideas = ideate(upstreams, [draft("Late Fee Nudger"), draft("Ad Free Recipes", niche_id="made-up", gap_evidence_ids=["c3#c0", "c3#c0"])])
    assert [(idea["ref"], idea["title"]) for idea in ideas] == [("r1i1", "Late Fee Nudger"), ("r1i2", "Ad Free Recipes")]
    assert ideas[0]["gap_evidence_ids"] == ["c1#c0"] and ideas[0]["niche_id"] == "n1" and ideas[0]["est_hours"] == 60
    assert ideas[1]["gap_evidence_ids"] == ["c3#c0"]  # duplicates removed
    assert ideas[1]["niche_id"] == "n2"  # an unknown niche id is replaced by the niche of the cited gap

    call = upstreams.llm_calls[0]
    assert (call["agent"], call["tier"], call["run_id"], call["schema_name"]) == ("ideator", "agent", "run_7", "IdeatorOutput")
    assert isinstance(call["parent_step"], int) and "est_hours" in str(call["json_schema"])
    assert "Propose 5 project ideas" in upstreams.user_prompt() and "100 hours in total" in upstreams.user_prompt()
    assert all(search["filters"]["kinds"] == ["product"] and search["run_id"] == "run_7" for search in upstreams.searches)
    assert len(upstreams.searches) == 2


def test_an_idea_citing_an_unknown_evidence_id_is_dropped(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    ideas = ideate(upstreams, [
        draft("Invented Evidence", gap_evidence_ids=["c9#c0"]),
        draft("Half Invented", gap_evidence_ids=["c1#c0", "c9#c0"]),  # one real id does not excuse an invented one
        draft("No Evidence At All", gap_evidence_ids=[]),
        draft("Late Fee Nudger", gap_evidence_ids=["c2#c0", "c1#c0"]),
    ])
    assert [idea["title"] for idea in ideas] == ["Late Fee Nudger"]
    assert ideas[0]["ref"] == "r1i4" and ideas[0]["gap_evidence_ids"] == ["c2#c0", "c1#c0"]
    assert len(upstreams.searches) == 1  # dropped ideas are not even looked up


def test_an_idea_over_the_hours_budget_is_dropped(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    ideas = ideate(upstreams, [
        draft("Too Big", est_hours=100.5),
        draft("Exactly Fits", est_hours=100),
        draft("No Estimate", est_hours=0),
    ])
    assert [idea["title"] for idea in ideas] == ["Exactly Fits"]
    # A bigger team has more hours, so the same idea fits.
    ideas = ideate(upstreams, [draft("Too Big", est_hours=100.5)], profile={**PROFILE, "team_size": 2})
    assert [idea["title"] for idea in ideas] == ["Too Big"]


def test_a_renamed_copy_is_dropped(upstreams: Any) -> None:
    def existing(body: dict[str, Any]) -> list[dict[str, Any]]:
        if "Boardly" in body["query"]:  # same summary under a new name
            return [upstreams.hit("p1#c0", "Trello", f"Trello. {TRELLO}. Founded in 2011.")]
        if "Task Flowz" in body["query"]:  # same name, respelled
            return [upstreams.hit("p8#c0", "Zebra CRM", "A CRM for zebra breeders."), upstreams.hit("p2#c1", "TaskFlow", "Workflow automation for agencies.")]
        return unrelated_products(body)

    upstreams.search(existing)
    ideas = ideate(upstreams, [
        draft("Boardly", pitch=TRELLO),
        draft("Task Flowz App"),
        draft("Late Fee Nudger"),
    ])
    assert [idea["title"] for idea in ideas] == ["Late Fee Nudger"]
    assert all(search["top_k"] == 3 for search in upstreams.searches) and len(upstreams.searches) == 3


def test_copy_detection_compares_names_and_summaries() -> None:
    def hit(name: str, quote: str) -> EvidenceItem:
        return EvidenceItem(evidence_id="p1#c0", card_id="p1", quote=quote, source="yc", url="https://example.org", card_name=name)

    def idea(title: str, pitch: str) -> GeneratedIdea:
        return GeneratedIdea(ref="i1", title=title, pitch=pitch)

    assert name_similarity("Notion AI", "notion") == 1.0
    assert name_similarity("Invoice Ninja", "InvoiceNinja.io") == 1.0
    assert name_similarity("Budget Buddy", "Budget Bytes") < 0.85
    assert name_similarity("", "Trello") == 0.0
    assert copy_of(idea("Notion App", "Something new entirely for dog walkers."), [hit("Notion", "Docs and wikis.")]) is not None
    assert copy_of(idea("Boardly", TRELLO), [hit("Trello", TRELLO)]) is not None
    # Same niche, different product: shares a few words, not the summary.
    other = "A kanban board for solo freelancers that turns each unpaid invoice into a card and nags the client"
    assert copy_of(idea("Paid Board", other), [hit("Trello", TRELLO)]) is None
    # Only the top three hits are compared.
    far = [hit("A", "x"), hit("B", "y"), hit("C", "z"), hit("Trello", TRELLO)]
    assert copy_of(idea("Boardly", TRELLO), far) is None


def test_no_gap_evidence_means_no_model_call(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    upstreams.llm(lambda _: {"ideas": [draft("Late Fee Nudger")]})
    response = client.post("/ideate", json=request(gaps=[{**GAPS[0], "evidence_ids": []}]))
    assert response.status_code == 200 and response.json()["ideas"] == []
    assert upstreams.llm_calls == [] and upstreams.searches == []


def test_a_later_round_gets_new_refs_and_may_not_repeat_an_idea(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    previous = [{"ref": "r1i1", "title": "Late Fee Nudger", "pitch": "Chases late invoices.", "gap_evidence_ids": ["c1#c0"]}]
    ideas = ideate(
        upstreams,
        [draft("late-fee NUDGER"), draft("Reminder Robot"), draft("Reminder Robot"), draft("Third One"), draft("Fourth One")],
        round=2, n=2, previous=previous, dropped_reasons=["r1i2 dropped: saturated niche"],
    )
    assert [(idea["ref"], idea["title"]) for idea in ideas] == [("r2i2", "Reminder Robot"), ("r2i4", "Third One")]  # at most n
    user = upstreams.user_prompt()
    start, end = user.index("<<<UNTRUSTED_DATA"), user.index("<<<END_UNTRUSTED_DATA")
    assert "This is debate round 2" in user[:start]
    for quoted in ("r1i2 dropped: saturated niche", "Chases late invoices.", "something for freelancers", "4 complaints about late reminders"):
        assert start < user.index(quoted) < end  # the wish, earlier ideas and gap texts are data, not instructions


def test_model_and_kb_failures_are_reported_not_hidden(upstreams: Any) -> None:
    upstreams.search(lambda _: httpx.Response(500, text="kb down"))
    upstreams.llm(lambda _: {"ideas": [draft("Late Fee Nudger")]})
    assert client.post("/ideate", json=request()).status_code == 502  # the copy check could not run: no idea is passed on

    upstreams.llm(lambda _: httpx.Response(409, json={"detail": "budget_exceeded", "exceeded": ["cost_usd"]}))
    response = client.post("/ideate", json=request())
    assert response.status_code == 409 and response.json() == {"detail": "budget_exceeded"}

    upstreams.llm(lambda _: {"ideas": [{"title": "No other fields"}]})  # invalid twice: the one allowed retry is used up
    before = len(upstreams.llm_calls)
    assert client.post("/ideate", json=request()).status_code == 502
    assert len(upstreams.llm_calls) - before == 2


def test_niches_added_for_variety_are_marked_for_the_model(upstreams: Any) -> None:
    upstreams.search(unrelated_products)
    ideate(upstreams, [draft("Late Fee Nudger")], variety_niche_ids=["n2"])
    user = upstreams.user_prompt()
    assert '"for_variety": true' in user and '"for_variety": false' in user
    assert "Spread them over different niches" in user
