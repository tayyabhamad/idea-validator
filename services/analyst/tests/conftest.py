"""Shared fixtures: a synthetic corpus with three obvious niches, and a quiet tracer. No network."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from datetime import date

import numpy as np
import pytest
from iv_analyst import main
from iv_analyst.config import AnalystConfig, load_config
from iv_analyst.repository import MemoryRepository

import ivcommon.trace
from ivcommon.schemas import IdeaCard

DIM = 8
# Launches per month for 2025-11 .. 2026-10 (the twelve complete months before the newest one).
RISING = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]  # 30 cards
SATURATED = [8, 8, 7, 7, 6, 6, 5, 4, 3, 3, 2, 1]  # 60 cards
FLAT = [1] * 12  # 12 cards, plus one in the newest month


def _month(index: int) -> date:
    """index 0 is 2025-11."""
    absolute = 2025 * 12 + 10 + index
    return date(absolute // 12, absolute % 12 + 1, 15)


def _vector(rng: np.random.Generator, axis: int, extra_axis: int | None = None) -> list[float]:
    vector = rng.normal(0, 0.03, DIM)
    vector[axis] += 1.0
    if extra_axis is not None:
        vector[extra_axis] += 0.6
    return [float(value) for value in vector]


def build_corpus() -> tuple[list[IdeaCard], dict[str, list[float]]]:
    rng = np.random.default_rng(7)
    cards: list[IdeaCard] = []
    vectors: dict[str, list[float]] = {}

    def add(card_id: str, kind: str, name: str, summary: str, day: date, vector: list[float]) -> None:
        cards.append(
            IdeaCard(id=card_id, name=name, summary=summary, problem=summary if kind == "complaint" else "",
                     source="hackernews", url=f"https://example.org/{card_id}", published_at=day, kind=kind)  # type: ignore[arg-type]
        )
        vectors[card_id] = vector

    topics = [
        ("inv", 0, RISING, "Invoice billing for freelancers who chase payments"),
        ("fit", 1, SATURATED, "Workout fitness tracker with gym training plans"),
        ("rec", 2, FLAT, "Recipe cooking planner with grocery meal lists"),
    ]
    for prefix, axis, launches, summary in topics:
        number = 0
        for month_index, count in enumerate(launches):
            for _ in range(count):
                number += 1
                add(f"{prefix}_p{number:02d}", "product", f"{prefix.capitalize()} product {number}", summary,
                    _month(month_index), _vector(rng, axis))
    # The newest month (2026-11) is only partly filled.
    add("rec_p13", "product", "Rec product 13", topics[2][3], date(2026, 11, 2), _vector(rng, 2))

    # Complaints in the invoice niche: two themes of four cards each, on their own axes.
    for number in range(4):
        add(f"inv_c_export{number}", "complaint", "No bulk export", "Invoice export to spreadsheet is missing, cannot export invoice history",
            _month(8 + number % 3), _vector(rng, 0, extra_axis=3))
        add(f"inv_c_late{number}", "complaint", "Late payers", "Invoice reminders for late clients never arrive, late payment reminders broken",
            _month(9 + number % 2), _vector(rng, 0, extra_axis=4))
    # One lone complaint in the recipe niche: too few to be a gap.
    add("rec_c_0", "complaint", "Ads everywhere", "Recipe pages are buried under ads", _month(5), _vector(rng, 2))
    return cards, vectors


@pytest.fixture(scope="session")
def corpus() -> tuple[list[IdeaCard], dict[str, list[float]]]:
    return build_corpus()


@pytest.fixture(scope="session")
def cfg() -> AnalystConfig:
    """The repository's settings, with k pinned to the three topics and small pages so paging is exercised."""
    return dataclasses.replace(load_config(), k_min=3, k_max=3, page_size=40)


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Traces go to stdout only, and no recorded-response directory leaks in from the environment."""
    monkeypatch.setattr(ivcommon.trace, "settings", dataclasses.replace(ivcommon.trace.settings, agentops_url="", redis_url=""))
    monkeypatch.delenv("LLM_REPLAY_DIR", raising=False)
    monkeypatch.delenv("LLM_RECORD_DIR", raising=False)


@pytest.fixture
def repo(cfg: AnalystConfig) -> Iterator[MemoryRepository]:
    memory = MemoryRepository()
    main.use_repository(memory)
    main.state.config = cfg
    yield memory
    main.use_repository(None)
    main.state.config = None
