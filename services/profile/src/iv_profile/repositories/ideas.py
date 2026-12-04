"""SQL for ideas, idea versions, verdicts and conversations."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Conversation, DimensionScoreRow, Idea, IdeaVersion, VerdictRow


class IdeaRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, idea_id: str) -> Idea | None:
        return self.session.get(Idea, idea_id)

    def list_by_user(self, user_id: str) -> Sequence[Idea]:
        query = select(Idea).where(Idea.user_id == user_id).order_by(Idea.created_at.desc(), Idea.id)
        return self.session.scalars(query).all()

    def add(self, idea: Idea) -> Idea:
        self.session.add(idea)
        self.session.flush()
        return idea

    # ------------------------------------------------------------------ versions
    def versions(self, idea_id: str) -> Sequence[IdeaVersion]:
        query = select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version)
        return self.session.scalars(query).all()

    def get_version(self, idea_id: str, version: int) -> IdeaVersion | None:
        return self.session.get(IdeaVersion, (idea_id, version))

    def latest_version(self, idea_id: str) -> IdeaVersion | None:
        query = (
            select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version.desc()).limit(1)
        )
        return self.session.scalar(query)

    def latest_version_numbers(self, idea_ids: Sequence[str]) -> dict[str, int]:
        if not idea_ids:
            return {}
        query = (
            select(IdeaVersion.idea_id, func.max(IdeaVersion.version))
            .where(IdeaVersion.idea_id.in_(idea_ids))
            .group_by(IdeaVersion.idea_id)
        )
        return {idea_id: int(version) for idea_id, version in self.session.execute(query).all()}

    def add_version(self, version: IdeaVersion) -> IdeaVersion:
        self.session.add(version)
        self.session.flush()
        return version


class VerdictRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, verdict: VerdictRow, scores: Sequence[DimensionScoreRow]) -> VerdictRow:
        self.session.add(verdict)
        self.session.flush()  # assigns the id the score rows point at
        for score in scores:
            score.verdict_id = verdict.id
            self.session.add(score)
        self.session.flush()
        return verdict

    def list_for_idea(self, idea_id: str, version: int | None = None) -> Sequence[VerdictRow]:
        """Oldest first: by version, then in the order they were stored."""
        query = select(VerdictRow).where(VerdictRow.idea_id == idea_id)
        if version is not None:
            query = query.where(VerdictRow.version == version)
        return self.session.scalars(query.order_by(VerdictRow.version, VerdictRow.id)).all()

    def latest_by_idea(self, idea_ids: Sequence[str]) -> dict[str, VerdictRow]:
        """The newest stored verdict of each idea."""
        if not idea_ids:
            return {}
        newest = (
            select(func.max(VerdictRow.id)).where(VerdictRow.idea_id.in_(idea_ids)).group_by(VerdictRow.idea_id)
        )
        rows = self.session.scalars(select(VerdictRow).where(VerdictRow.id.in_(newest))).all()
        return {row.idea_id: row for row in rows}

    def scores(self, verdict_id: int) -> Sequence[DimensionScoreRow]:
        query = select(DimensionScoreRow).where(DimensionScoreRow.verdict_id == verdict_id)
        return self.session.scalars(query).all()


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, idea_id: str) -> Conversation | None:
        return self.session.get(Conversation, idea_id)

    def save(self, conversation: Conversation) -> Conversation:
        self.session.add(conversation)
        self.session.flush()
        return conversation
