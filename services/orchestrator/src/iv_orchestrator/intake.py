"""Decide in code whether a clarifying question is worth asking.

A question is asked only when its answer would change a gate or a score. The checks here are
plain text rules with no model. Only when at least one fires does the orchestrator make one
model call to word the questions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ivcommon.schemas import StudentProfile

MAX_QUESTIONS = 3


@dataclass(frozen=True)
class Need:
    id: str
    why: str  # the gate or score the answer changes
    default_text: str  # used when the wording call fails


TARGET_USER = Need(
    "target_user",
    "Changes the demand_pain score and the duplicate gate: both depend on who the product is for.",
    "Who exactly is this for? Name the kind of person or team that has the problem.",
)
SCOPE = Need(
    "scope",
    "Changes the feasibility gate: build effort cannot be estimated without a scope.",
    "What are the two or three core features of the first version?",
)
HOURS = Need(
    "hours",
    "Changes the feasibility gate: it compares build effort with the hours you have.",
    "How many hours per week can you work on this, and for how many weeks?",
)

_AUDIENCE = re.compile(
    r"\b(?:students?|teachers?|tutors?|developers?|engineers?|designers?|freelancers?|founders?|owners?|managers?"
    r"|teams?|companies|businesses|startups?|parents?|patients?|doctors?|nurses?|farmers?|drivers?|shoppers?"
    r"|customers?|clients?|users?|people|researchers?|writers?|gamers?|travell?ers?|landlords?|tenants?"
    r"|recruiters?|employees?|sellers?|buyers?|creators?|musicians?|athletes?|kids|children|seniors|beginners"
    r"|learners?|readers?|players?|admins?|analysts?|marketers?|commuters?|volunteers?|shops?|restaurants?"
    r"|clinics?|schools?|universit(?:y|ies)|anyone who|those who)\b",
    re.IGNORECASE,
)
_SCOPE = re.compile(
    r"\b(?:apps?|websites?|web ?apps?|sites?|platforms?|tools?|plugins?|extensions?|bots?|apis?|dashboards?|cli"
    r"|librar(?:y|ies)|services?|marketplaces?|games?|devices?|mobile|android|ios|browser|scripts?|features?|mvp"
    r"|tracks?|generates?|schedules?|match(?:es)?|recommends?|summari[sz]es?|analy[sz]es?|automates?|manages?"
    r"|monitors?|detects?|converts?|search(?:es)?|notif(?:y|ies)|syncs?|scans?|reminds?|compares?|imports?|exports?)\b",
    re.IGNORECASE,
)
_MIN_WORDS = 8
_HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:h\b|hrs?\b|hours?\b)", re.IGNORECASE)
_WEEKS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:weeks?\b|wks?\b)", re.IGNORECASE)
_MONTHS = re.compile(r"(\d+(?:\.\d+)?)\s*months?\b", re.IGNORECASE)


def question_needs(text: str, profile: StudentProfile, profile_found: bool = True) -> list[Need]:
    """The questions whose answers would change a gate or a score. Empty for a complete idea."""
    needs: list[Need] = []
    if not _AUDIENCE.search(text):
        needs.append(TARGET_USER)
    if len(text.split()) < _MIN_WORDS or not _SCOPE.search(text):
        needs.append(SCOPE)
    if not profile_found or profile.hours_per_week <= 0 or profile.weeks_available <= 0:
        needs.append(HOURS)
    return needs[:MAX_QUESTIONS]


def parse_hours_answer(answer: str) -> dict[str, float]:
    """Read "8 hours a week for 10 weeks" into profile fields. Fields that are not stated are left out."""
    found: dict[str, float] = {}
    hours = _HOURS.search(answer)
    if hours and 0 < float(hours.group(1)) <= 168:
        found["hours_per_week"] = float(hours.group(1))
    weeks = _WEEKS.search(answer)
    months = _MONTHS.search(answer)
    if weeks and 0 < float(weeks.group(1)) <= 104:
        found["weeks_available"] = float(weeks.group(1))
    elif months and 0 < float(months.group(1)) <= 24:
        found["weeks_available"] = round(float(months.group(1)) * 4.345, 1)
    return found


def with_answers(text: str, questions: dict[str, str], answers: dict[str, str]) -> str:
    """Append the answers to the idea text, each beside the question it answers."""
    lines = [
        f"- {questions.get(qid, qid)} {answer.strip()}"
        for qid, answer in answers.items()
        if answer and answer.strip()
    ]
    if not lines:
        return text
    return text.rstrip() + "\n\nClarifications from the author:\n" + "\n".join(lines)
