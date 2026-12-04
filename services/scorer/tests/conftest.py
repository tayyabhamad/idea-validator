"""Shared fixtures: traces are collected in memory, so no test reaches AgenticOps or Redis."""

from __future__ import annotations

import itertools

import pytest

from ivcommon.schemas import EvidenceItem, TraceRecord
from ivcommon.trace import Tracer


@pytest.fixture(autouse=True)
def traces(monkeypatch: pytest.MonkeyPatch) -> list[TraceRecord]:
    records: list[TraceRecord] = []
    counter = itertools.count(1)

    async def emit(self: Tracer, record: TraceRecord) -> None:
        records.append(record)

    async def next_step(self: Tracer, run_id: str) -> int:
        return next(counter)

    monkeypatch.setattr(Tracer, "emit", emit)
    monkeypatch.setattr(Tracer, "next_step", next_step)
    monkeypatch.delenv("LLM_REPLAY_DIR", raising=False)
    monkeypatch.delenv("LLM_RECORD_DIR", raising=False)
    return records


@pytest.fixture
def evidence() -> list[EvidenceItem]:
    return [
        EvidenceItem(
            evidence_id="hn_1#c0", card_id="hn_1", source="hackernews", url="https://news.example/1", kind="complaint",
            quote="A third of my invoices are paid late. I spend every Friday writing reminders.",
        ),
        EvidenceItem(
            evidence_id="gh_2#c1", card_id="gh_2", source="github", url="https://code.example/2",
            quote="I wrote a cron script that emails overdue clients.",
        ),
    ]
