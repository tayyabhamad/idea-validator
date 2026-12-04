"""Rules for ideas, their versions, stored verdicts and conversations."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ivcommon.schemas import Verdict

from ..errors import Conflict, NotFound
from ..models import Conversation, DimensionScoreRow, Idea, IdeaVersion, VerdictRow
from ..repositories.ideas import ConversationRepository, IdeaRepository, VerdictRepository
from ..repositories.users import UserRepository
from ..schemas import ConversationOut, IdeaCreate, IdeaOut, Turn, VerdictStored, VerdictSummary, VersionOut
from .ids import new_id


def _summary(row: VerdictRow | None) -> VerdictSummary | None:
    if row is None:
        return None
    return VerdictSummary(
        version=row.version, verdict=row.verdict, stability=row.stability,
        score=row.score, confidence=row.confidence, run_id=row.run_id,
    )


def _idea_out(idea: Idea, latest_version: int = 0, text: str = "", verdict: VerdictRow | None = None) -> IdeaOut:
    return IdeaOut(
        id=idea.id, user_id=idea.user_id, title=idea.title, source=idea.source, created_at=idea.created_at,
        latest_version=latest_version, text=text, latest_verdict=_summary(verdict),
    )


class IdeaService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.ideas = IdeaRepository(session)
        self.verdicts = VerdictRepository(session)

    def _idea(self, idea_id: str) -> Idea:
        idea = self.ideas.get(idea_id)
        if idea is None:
            raise NotFound("idea not found")
        return idea

    def create(self, body: IdeaCreate) -> IdeaOut:
        if self.users.get(body.user_id) is None:
            raise NotFound("user not found")
        idea = self.ideas.add(Idea(id=new_id("idea"), user_id=body.user_id, title=body.title, source=body.source))
        version = 0
        if body.text is not None:
            self.ideas.add_version(
                IdeaVersion(idea_id=idea.id, version=1, text=body.text, change_note=body.change_note)
            )
            version = 1
        self.session.commit()
        return _idea_out(idea, version, body.text or "")

    def get(self, idea_id: str) -> IdeaOut:
        idea = self._idea(idea_id)
        latest = self.ideas.latest_version(idea_id)
        verdict = self.verdicts.latest_by_idea([idea_id]).get(idea_id)
        return _idea_out(idea, latest.version if latest else 0, latest.text if latest else "", verdict)

    def list_for_user(self, user_id: str) -> list[IdeaOut]:
        """Newest first, each with its latest version number and latest verdict (the history view)."""
        ideas = self.ideas.list_by_user(user_id)
        ids = [idea.id for idea in ideas]
        versions = self.ideas.latest_version_numbers(ids)
        verdicts = self.verdicts.latest_by_idea(ids)
        return [_idea_out(idea, versions.get(idea.id, 0), "", verdicts.get(idea.id)) for idea in ideas]

    def add_version(self, idea_id: str, text: str, change_note: str = "") -> VersionOut:
        self._idea(idea_id)
        latest = self.ideas.latest_version(idea_id)
        number = (latest.version if latest else 0) + 1
        try:
            row = self.ideas.add_version(
                IdeaVersion(idea_id=idea_id, version=number, text=text, change_note=change_note)
            )
            self.session.commit()
        except IntegrityError as exc:  # another request took this version number first
            self.session.rollback()
            raise Conflict("version was created by another request, try again") from exc
        return VersionOut(
            idea_id=idea_id, version=row.version, text=row.text, change_note=row.change_note, created_at=row.created_at
        )

    def versions(self, idea_id: str) -> list[VersionOut]:
        """Every version, oldest first, each with its stored verdict when it has one (the newest if several)."""
        self._idea(idea_id)
        newest: dict[int, VerdictRow] = {}
        for row in self.verdicts.list_for_idea(idea_id):
            newest[row.version] = row  # rows arrive oldest first, so the last one wins
        return [
            VersionOut(
                idea_id=idea_id, version=v.version, text=v.text, change_note=v.change_note, created_at=v.created_at,
                verdict=Verdict.model_validate(newest[v.version].payload) if v.version in newest else None,
            )
            for v in self.ideas.versions(idea_id)
        ]


class VerdictService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.ideas = IdeaRepository(session)
        self.verdicts = VerdictRepository(session)

    def store(self, verdict: Verdict) -> VerdictStored:
        """Store the `Verdict` and one row per dimension score.

        A verdict for a version that has no row yet (a what-if) creates that version, with the text
        of the version before it, so the history always shows what the verdict belongs to.
        """
        if self.ideas.get(verdict.idea_id) is None:
            raise NotFound("idea not found")
        if self.ideas.get_version(verdict.idea_id, verdict.version) is None:
            previous = self.ideas.latest_version(verdict.idea_id)
            self.ideas.add_version(IdeaVersion(
                idea_id=verdict.idea_id, version=verdict.version, text=previous.text if previous else "",
                change_note=f"created with the verdict of run {verdict.run_id}" if verdict.run_id else "",
            ))
        by_dimension = {score.dimension: score for score in verdict.scores}  # one row per dimension
        row = self.verdicts.add(
            VerdictRow(
                idea_id=verdict.idea_id, version=verdict.version, run_id=verdict.run_id, verdict=verdict.verdict,
                stability=verdict.stability, score=verdict.score, confidence=verdict.confidence,
                payload=verdict.model_dump(mode="json"),
            ),
            [
                DimensionScoreRow(
                    dimension=score.dimension, score=score.score, confidence=score.confidence,
                    evidence_ids=list(score.evidence_ids),
                )
                for score in by_dimension.values()
            ],
        )
        self.session.commit()
        return VerdictStored(id=row.id, idea_id=row.idea_id, version=row.version)

    def list_for_idea(self, idea_id: str, version: int | None = None) -> list[Verdict]:
        """Oldest first. The last item is the latest verdict."""
        if self.ideas.get(idea_id) is None:
            raise NotFound("idea not found")
        return [Verdict.model_validate(row.payload) for row in self.verdicts.list_for_idea(idea_id, version)]


class ConversationService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.ideas = IdeaRepository(session)
        self.conversations = ConversationRepository(session)

    def _require_idea(self, idea_id: str) -> None:
        if self.ideas.get(idea_id) is None:
            raise NotFound("idea not found")

    def get(self, idea_id: str) -> ConversationOut:
        self._require_idea(idea_id)
        row = self.conversations.get(idea_id)
        return ConversationOut(idea_id=idea_id, turns=list(row.turns) if row else [])

    def add_turn(self, idea_id: str, turn: Turn) -> ConversationOut:
        self._require_idea(idea_id)
        if turn.ts is None:
            turn.ts = datetime.now(UTC)
        entry = turn.model_dump(mode="json", exclude_none=True)
        row = self.conversations.get(idea_id)
        if row is None:
            row = Conversation(idea_id=idea_id, turns=[entry])
        else:
            row.turns = [*row.turns, entry]  # a new list, so the change is seen and written
        self.conversations.save(row)
        self.session.commit()
        return ConversationOut(idea_id=idea_id, turns=list(row.turns))
