"""Small models the shared schema file does not define. Each is listed in the pull request."""

from __future__ import annotations

from typing import Any

from pydantic import AliasChoices, Field

from ivcommon.schemas import Model, Objection


class AnswerBody(Model):
    answers: dict[str, str]


class ApproveBody(Model):
    approve: bool


class StepRecord(Model):
    """A stored step result (profile `GET/PUT /runs/{id}/steps/{name}`)."""

    input_hash: str = ""
    output: Any = None


class CacheEntry(Model):
    """Profile `GET /cache/{key}`."""

    hit: bool = False
    value: Any = None


class IdeaRecord(Model):
    """Profile `GET /ideas/{id}` and `POST /ideas`."""

    id: str = Field(validation_alias=AliasChoices("id", "idea_id"))
    title: str = ""
    text: str = ""
    version: int = Field(default=1, validation_alias=AliasChoices("latest_version", "version"))


class DebateObjection(Objection):
    """An objection as the Skeptic sends it in a Discover debate.

    `fatal` is not in the shared `Objection` model. When the Skeptic sets it, it decides whether a
    supported objection defeats the idea; when it is absent, `discover.is_defeating` applies a rule.
    """

    fatal: bool | None = None


class DebateObjections(Model):
    objections: list[DebateObjection] = Field(default_factory=list)


class QuestionText(Model):
    id: str
    text: str = Field(min_length=3, max_length=400)


class QuestionsOut(Model):
    """What the question-wording prompt returns."""

    questions: list[QuestionText] = Field(default_factory=list)


class RewriteOut(Model):
    """What the what-if rewrite prompt returns."""

    text: str = Field(min_length=20, max_length=8000)
    summary: str = ""
