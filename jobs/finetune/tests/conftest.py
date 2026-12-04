"""Fixtures for the fine-tuning pipeline tests: synthetic cards and dataset rows.

Nothing here touches the network, a GPU or a model. Prompts are built by the scorer's real
`build_messages`, so the tests also notice if that contract changes.
"""

from __future__ import annotations

import copy
import itertools
import json
import re
from typing import Any

import pytest
from iv_finetune.build_dataset import pending_rows
from iv_finetune.candidates import form_candidates
from iv_finetune.cards import LocalIndex
from iv_finetune.common import load_config
from iv_finetune.hosted import Reply

from ivcommon.schemas import IdeaCard

TOPICS = [
    ("invoice", "freelancers", "late invoices cost hours of reminder emails every week"),
    ("timetable", "students", "finding a common free slot across timetables takes days of messages"),
    ("testing", "developers", "flaky tests waste hours in continuous integration pipelines"),
    ("notes", "researchers", "notes are scattered across apps and impossible to search"),
    ("recipes", "home cooks", "planning meals from what is left in the fridge is tedious"),
    ("logging", "site reliability engineers", "log search is slow and expensive during incidents"),
]


def make_cards() -> list[IdeaCard]:
    cards: list[IdeaCard] = []
    for n, (topic, customer, problem) in enumerate(TOPICS):
        for k in range(6):
            cards.append(IdeaCard(
                id=f"card_p{n}{k}", name=f"{topic.title()}Kit{k}",
                summary=f"A {topic} assistant, edition {k}, that helps {customer} handle {topic} chores automatically",
                problem=f"{customer.capitalize()} report that {problem}", customer=customer, niche_tags=[topic],
                source="github" if k % 2 else "hackernews", url=f"https://example.org/{topic}/{k}",
                text=f"{topic.title()}Kit{k} was built because {problem}. It imports existing {topic} data, "
                     f"sends reminders, and shows a weekly {topic} report for {customer}. Variant {k} adds exports.",
                kind="product", funding_usd=2_000_000 if k == 0 else None,
            ))
        for k in range(2):
            cards.append(IdeaCard(
                id=f"card_c{n}{k}", name=f"Ask: why is {topic} still so painful ({k})",
                summary=f"{customer.capitalize()} complain about {topic} tools", problem=f"{problem}, and no {topic} tool fixes it",
                customer=customer, niche_tags=[topic], source="hackernews", url=f"https://example.org/{topic}/complaint/{k}",
                text=f"Every week the same story: {problem}. I tried three {topic} tools and gave up on each.", kind="complaint",
            ))
    cards.append(IdeaCard(
        id="card_yc1", name="FundedInvoiceCo", summary="Invoice automation for freelancers backed by an accelerator",
        problem="late invoices", customer="freelancers", source="yc", url="https://example.org/yc/1", text="Invoice automation.",
    ))
    return cards


@pytest.fixture(scope="session")
def settings() -> dict[str, Any]:
    return load_config()["dataset"]


@pytest.fixture(scope="session")
def cards() -> list[IdeaCard]:
    return make_cards()


@pytest.fixture(scope="session")
def index(cards: list[IdeaCard], settings: dict[str, Any]) -> LocalIndex:
    return LocalIndex(cards, settings["chunking"])


@pytest.fixture(scope="session")
def _unlabelled(cards: list[IdeaCard], index: LocalIndex, settings: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = list(itertools.islice(form_candidates(cards, settings, 13), 30))
    return list(pending_rows(candidates, index, settings, {}))


def with_label(row: dict[str, Any], score: int) -> dict[str, Any]:
    label = {"score": score, "confidence": 0.7, "evidence_ids": row["evidence_ids"][:1], "reason": "Fixture reason."}
    return {**row, "label": label, "draft": dict(label), "draft_model": "test/model", "cost_usd": 0.0001,
            "checked": False, "checked_by": None}


@pytest.fixture
def rows(_unlabelled: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """About 180 labelled rows from 30 ideas, every score level present in every dimension."""
    return [with_label(copy.deepcopy(row), (number + number // 6) % 6) for number, row in enumerate(_unlabelled)]


class FakeHosted:
    """Stands in for the hosted model: cites the first shown id, cycles through the score levels."""

    def __init__(self, bad_every: int = 0, cost: float = 0.0001) -> None:
        self.calls = 0
        self.bad_every = bad_every
        self.cost = cost
        self.model = "test/model"

    def estimate_cost(self, messages: Any, max_tokens: int) -> float:
        return self.cost

    def chat(self, messages: Any, schema: Any = None, temperature: float = 0.1, max_tokens: int = 220) -> Reply:
        self.calls += 1
        shown = re.findall(r"^\[([^\]]+)\]", messages[1]["content"], flags=re.M)
        cited = ["card_missing#c9"] if self.bad_every and self.calls % self.bad_every == 0 else shown[:1]
        score = (self.calls + self.calls // 6) % 6  # every dimension sees every level over a few ideas
        content = json.dumps({"score": score, "confidence": 0.8, "evidence_ids": cited, "reason": "Because of the evidence."})
        return Reply(content, self.model, 400, 40, self.cost, 0.01)


@pytest.fixture
def fake_hosted() -> type[FakeHosted]:
    return FakeHosted
