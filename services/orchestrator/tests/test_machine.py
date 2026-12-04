"""The transition function on its own: every transition of every workflow, with no I/O."""

from __future__ import annotations

import pytest
from iv_orchestrator import machine as m
from iv_orchestrator.discover import DISCOVER_HANDLERS
from iv_orchestrator.intake import parse_hours_answer, question_needs, with_answers
from iv_orchestrator.validate import VALIDATE_HANDLERS

from ivcommon.schemas import BudgetExtend, BudgetState, StudentProfile

# --------------------------------------------------------------------------- the plain path


@pytest.mark.parametrize(
    ("kind", "state", "expected"),
    [
        ("validate", m.INTAKE, m.EVIDENCE),
        ("validate", m.EVIDENCE, m.SCORE),
        ("validate", m.SCORE, m.VERDICT),
        ("validate", m.VERDICT, m.CHALLENGE),
        ("validate", m.CHALLENGE, m.CARD),
        ("validate", m.CARD, m.DONE),
        ("whatif", m.APPLY_CHANGE, m.INTAKE),
        ("whatif", m.INTAKE, m.EVIDENCE),
        ("whatif", m.CARD, m.DONE),
        ("challenge", m.LOAD_VERDICT, m.CHALLENGE),
        ("challenge", m.CHALLENGE, m.CARD),
        ("challenge", m.CARD, m.DONE),
        ("discover", m.REQUEST, m.NICHES),
        ("discover", m.NICHES, m.IDEATE),
        ("discover", m.IDEATE, m.GAP_ANALYSIS),
        ("discover", m.GAP_ANALYSIS, m.SKEPTIC),
        ("discover", m.SKEPTIC, m.CRITIC),
        ("discover", m.VALIDATE_SURVIVORS, m.RANK),
        ("discover", m.RANK, m.DONE),
    ],
)
def test_plain_transitions(kind: str, state: str, expected: str) -> None:
    assert m.next_state(kind, state, {}) == expected


@pytest.mark.parametrize(
    ("kind", "path"),
    [
        ("validate", ["INTAKE", "EVIDENCE", "SCORE", "VERDICT", "CHALLENGE", "CARD", "DONE"]),
        ("whatif", ["APPLY_CHANGE", "INTAKE", "EVIDENCE", "SCORE", "VERDICT", "CHALLENGE", "CARD", "DONE"]),
        ("challenge", ["LOAD_VERDICT", "CHALLENGE", "CARD", "DONE"]),
        ("discover", ["REQUEST", "NICHES", "IDEATE", "GAP_ANALYSIS", "SKEPTIC", "CRITIC", "VALIDATE_SURVIVORS",
                      "RANK", "DONE"]),
    ],
)
def test_each_workflow_walks_from_its_first_state_to_done(kind: str, path: list[str]) -> None:
    walked = [m.INITIAL[kind]]
    while walked[-1] not in m.TERMINAL:
        walked.append(m.next_state(kind, walked[-1], {"survivors": 4, "enough": 4}))
    assert walked == path


def test_every_state_has_a_handler() -> None:
    handlers = {**VALIDATE_HANDLERS, **DISCOVER_HANDLERS}
    states = {state for flow in m.FLOWS.values() for state in flow}
    assert states == set(handlers)
    assert set(m.SURVIVOR_STATES) <= set(m.VALIDATE_FLOW) and states >= m.COSTLY


# --------------------------------------------------------------------------- waits, stops and failures


def test_intake_with_questions_waits_for_answers() -> None:
    assert m.next_state("validate", m.INTAKE, {"questions": 2}) == m.WAITING_ANSWER


def test_waiting_for_answers_stays_until_they_arrive_then_returns_to_intake() -> None:
    assert m.next_state("validate", m.WAITING_ANSWER, {"questions": 2, "resume": m.INTAKE}) == m.WAITING_ANSWER
    assert m.next_state("validate", m.WAITING_ANSWER, {"questions": 0, "resume": m.INTAKE}) == m.INTAKE


def test_a_cached_verdict_goes_straight_to_the_card() -> None:
    assert m.next_state("validate", m.INTAKE, {"cache_hit": True}) == m.CARD
    assert m.next_state("validate", m.EVIDENCE, {"cache_hit": True}) == m.SCORE  # only INTAKE takes the shortcut


def test_a_blocked_input_fails_the_run() -> None:
    assert m.next_state("validate", m.INTAKE, {"blocked": True}) == m.FAILED
    assert m.next_state("discover", m.REQUEST, {"blocked": True}) == m.FAILED


@pytest.mark.parametrize("state", [m.EVIDENCE, m.SCORE, m.CHALLENGE, m.APPLY_CHANGE])
def test_a_pending_approval_pauses_any_state(state: str) -> None:
    assert m.next_state("whatif", state, {"approval": True}) == m.WAITING_APPROVAL


def test_waiting_for_approval_returns_to_the_state_that_asked() -> None:
    assert m.next_state("validate", m.WAITING_APPROVAL, {"approval": True, "resume": m.EVIDENCE}) == m.WAITING_APPROVAL
    assert m.next_state("validate", m.WAITING_APPROVAL, {"approval": False, "resume": m.EVIDENCE}) == m.EVIDENCE
    assert m.next_state("validate", m.WAITING_APPROVAL, {"approval": False, "resume": m.SCORE}) == m.SCORE
    assert m.next_state("discover", m.WAITING_APPROVAL, {"resume": m.VALIDATE_SURVIVORS}) == m.VALIDATE_SURVIVORS


def test_a_wait_with_no_remembered_state_restarts_from_the_first_state() -> None:
    # After a restart the run walks again from the start; stored steps make that cheap.
    assert m.next_state("validate", m.WAITING_APPROVAL, {"resume": ""}) == m.INTAKE
    assert m.next_state("discover", m.WAITING_APPROVAL, {}) == m.REQUEST


def test_an_error_fails_the_run_from_any_state() -> None:
    for state in (m.INTAKE, m.SCORE, m.WAITING_APPROVAL):
        assert m.next_state("validate", state, {"error": "boom"}) == m.FAILED


def test_end_states_do_not_move() -> None:
    assert m.next_state("validate", m.DONE, {"error": "late"}) == m.DONE
    assert m.next_state("discover", m.FAILED, {}) == m.FAILED


def test_unknown_kinds_and_foreign_states_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown run kind"):
        m.next_state("party", m.INTAKE, {})
    with pytest.raises(ValueError, match="not a state"):
        m.next_state("validate", m.IDEATE, {})
    with pytest.raises(ValueError, match="cannot resume"):
        m.next_state("challenge", m.WAITING_APPROVAL, {"resume": m.EVIDENCE})


# --------------------------------------------------------------------------- the debate loop


def debate(survivors: int, round_no: int, **extra: object) -> dict[str, object]:
    return {"survivors": survivors, "enough": 4, "round": round_no, "max_rounds": 3, **extra}


def test_critic_starts_another_round_while_too_few_ideas_survive() -> None:
    assert m.next_state("discover", m.CRITIC, debate(2, 1)) == m.IDEATE
    assert m.next_state("discover", m.CRITIC, debate(3, 2)) == m.IDEATE


def test_critic_stops_early_when_enough_ideas_survive() -> None:
    assert m.next_state("discover", m.CRITIC, debate(4, 1)) == m.VALIDATE_SURVIVORS
    assert m.next_state("discover", m.CRITIC, debate(6, 2)) == m.VALIDATE_SURVIVORS


def test_critic_stops_after_the_last_round_even_with_no_survivor() -> None:
    assert m.next_state("discover", m.CRITIC, debate(0, 3)) == m.VALIDATE_SURVIVORS


def test_critic_stops_when_the_budget_extension_was_declined() -> None:
    assert m.next_state("discover", m.CRITIC, debate(1, 1, stopped=True)) == m.VALIDATE_SURVIVORS


# --------------------------------------------------------------------------- status and budget


def test_status_for_each_kind_of_state() -> None:
    assert m.status_for(m.SCORE) == "running" and m.status_for(m.DONE) == "done" and m.status_for(m.FAILED) == "failed"
    assert m.status_for(m.WAITING_ANSWER) == "waiting_answer"
    assert m.status_for(m.WAITING_APPROVAL) == "waiting_approval"


def spent(**used: float) -> BudgetState:
    caps = {"tokens": 1000, "pages": 10, "steps": 50, "cost_usd": 0.05}
    return BudgetState(run_id="r", caps=caps, **used)  # type: ignore[arg-type]


def test_over_budget_names_the_counters_at_their_cap() -> None:
    assert m.over_budget(spent(tokens=999, cost_usd=0.049)) == []
    assert m.over_budget(spent(tokens=1000)) == ["tokens"]
    assert m.over_budget(spent(cost_usd=0.05, pages=12)) == ["cost_usd", "pages"]


def test_over_budget_counts_what_a_step_would_add() -> None:
    estimate = BudgetExtend(cost_usd=0.02, pages=12)
    assert m.over_budget(spent(cost_usd=0.02, pages=0), estimate) == ["pages"]  # 12 pages do not fit in 10
    assert m.over_budget(spent(cost_usd=0.04), BudgetExtend(cost_usd=0.02)) == ["cost_usd"]
    assert m.over_budget(spent(cost_usd=0.03), BudgetExtend(cost_usd=0.02)) == []


def test_a_counter_without_a_cap_is_unlimited_and_reported_excess_is_kept() -> None:
    assert m.over_budget(BudgetState(run_id="r", tokens=10**9)) == []
    assert m.over_budget(BudgetState(run_id="r", exceeded=["steps"])) == ["steps"]


# --------------------------------------------------------------------------- when to ask a question

PROFILE = StudentProfile(user_id="u")
COMPLETE = "A mobile app for nursing students that schedules clinical shifts and reminds them of deadlines."


def needs(text: str, profile: StudentProfile = PROFILE, found: bool = True) -> list[str]:
    return [need.id for need in question_needs(text, profile, found)]


def test_a_complete_idea_needs_no_question() -> None:
    assert needs(COMPLETE) == []


def test_no_target_user_asks_who_it_is_for() -> None:
    assert needs("A browser extension that summarises long articles into three bullet points automatically.") == [
        "target_user"
    ]


def test_no_scope_asks_what_will_be_built() -> None:
    assert needs("Help freelancers get paid on time, because late payment hurts them a lot.") == ["scope"]
    assert needs("An app for students.") == ["scope"]  # too short to estimate any effort


def test_missing_hours_asks_about_time_only_then() -> None:
    assert needs(COMPLETE, StudentProfile(user_id="u", hours_per_week=0)) == ["hours"]
    assert needs(COMPLETE, PROFILE, found=False) == ["hours"]
    assert needs("Something clever with AI.", StudentProfile(user_id="u", weeks_available=0)) == [
        "target_user", "scope", "hours",
    ]


def test_every_question_says_which_gate_or_score_it_changes() -> None:
    for need in question_needs("Something clever.", PROFILE, False):
        assert "gate" in need.why or "score" in need.why


def test_hours_answer_is_read_into_profile_fields() -> None:
    assert parse_hours_answer("About 8 hours a week for 10 weeks") == {"hours_per_week": 8.0, "weeks_available": 10.0}
    assert parse_hours_answer("6h per week, 3 months") == {"hours_per_week": 6.0, "weeks_available": 13.0}
    assert parse_hours_answer("not sure yet") == {}
    assert parse_hours_answer("900 hours a week") == {}  # more hours than a week has


def test_answers_are_appended_beside_their_questions() -> None:
    text = with_answers("An idea.", {"scope": "What will it do?"}, {"scope": " Split bills ", "other": ""})
    assert text == "An idea.\n\nClarifications from the author:\n- What will it do? Split bills"
    assert with_answers("An idea.", {}, {}) == "An idea."
