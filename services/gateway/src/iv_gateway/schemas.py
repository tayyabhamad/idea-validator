"""Bodies of the public API that `ivcommon.schemas` does not define (architecture section 4).

Everything a browser sends is checked here, before any other service sees it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from ivcommon.schemas import Dimension, Model, Verdict, WhatIfChange

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"

Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=EMAIL_PATTERN)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
IdeaText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=2000)]
Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]

CHANGE_FIELDS = ("dimension", "new_score", "effort_hours", "hours_per_week", "weeks_available", "team_size")


# --------------------------------------------------------------------------- auth


class RegisterBody(Model):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class LoginBody(Model):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class TokenOut(Model):
    token: str
    user_id: str


# --------------------------------------------------------------------------- starting runs


class ValidateBody(Model):
    """Either a new idea (`title` and `text`) or an existing one (`idea_id`)."""

    title: Title | None = None
    text: IdeaText | None = None
    idea_id: Identifier | None = None

    @model_validator(mode="after")
    def _new_or_existing(self) -> Self:
        if self.idea_id is not None:
            if self.title is not None or self.text is not None:
                raise ValueError("send either idea_id, or title and text, not both")
        elif self.title is None or self.text is None:
            raise ValueError("title and text are required when idea_id is not given")
        return self


class DiscoverBody(Model):
    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    # Also look in a few niches outside the profile's interests, for more varied ideas.
    explore: bool = True


class ChallengeBody(Model):
    dimension: Dimension
    claim: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class WhatIfBody(WhatIfChange):
    """Either one of the verdict's own suggestions (`option_index`) or a change spelled out."""

    option_index: int | None = Field(default=None, ge=0, le=50)

    @model_validator(mode="after")
    def _option_or_change(self) -> Self:
        spelled_out = any(getattr(self, name) is not None for name in CHANGE_FIELDS)
        if self.option_index is not None and spelled_out:
            raise ValueError("send either option_index or a change, not both")
        if self.option_index is None and not spelled_out:
            raise ValueError("send option_index or at least one change")
        if (self.dimension is None) != (self.new_score is None):
            raise ValueError("dimension and new_score go together")
        return self

    def change(self) -> WhatIfChange | None:
        if self.option_index is not None:
            return None
        return WhatIfChange.model_validate(self.model_dump(exclude={"option_index"}))


class RunStarted(Model):
    run_id: str
    idea_id: str | None = None


# --------------------------------------------------------------------------- answering a waiting run


class AnswerBody(Model):
    answers: dict[
        Annotated[str, StringConstraints(min_length=1, max_length=64)],
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)],
    ] = Field(min_length=1, max_length=20)


class ApproveBody(Model):
    approve: bool


# --------------------------------------------------------------------------- comparison


class CompareSide(Model):
    idea_id: str
    title: str = ""
    version: int | None = None  # None: the idea has no verdict yet
    verdict: str | None = None
    stability: str | None = None
    score: float | None = None
    confidence: float | None = None


class CompareCell(Model):
    score: float | None = None
    confidence: float | None = None


class CompareDimension(Model):
    dimension: str
    a: CompareCell
    b: CompareCell
    delta: float | None = None  # b minus a, when both have a score


class CompareOut(Model):
    a: CompareSide
    b: CompareSide
    dimensions: list[CompareDimension]


# --------------------------------------------------------------------------- history


class LatestVerdict(Model):
    version: int
    verdict: str
    stability: str
    score: float | None = None
    confidence: float | None = None


class IdeaItem(Model):
    id: str
    title: str
    source: str = "own"
    created_at: datetime | None = None
    latest_version: int = 0
    latest_verdict: LatestVerdict | None = None


class IdeaVersionItem(Model):
    idea_id: str
    version: int
    title: str = ""  # the idea's title: a version changes the text, never the title
    text: str
    change_note: str = ""
    created_at: datetime | None = None
    verdict: Verdict | None = None
