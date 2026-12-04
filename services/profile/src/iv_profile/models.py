"""Tables of Postgres schema `app` (architecture section 6). Migrations are the source of the DDL."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, MetaData, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "app"


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column("hash", String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.users.id"), primary_key=True)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    hours_per_week: Mapped[float] = mapped_column(Float)
    weeks_available: Mapped[float] = mapped_column(Float)
    team_size: Mapped[int] = mapped_column(Integer)
    compute: Mapped[str] = mapped_column(String(20))
    goal: Mapped[str] = mapped_column(String(20))
    interests: Mapped[list[str]] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Idea(Base):
    __tablename__ = "ideas"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20), default="own")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class IdeaVersion(Base):
    __tablename__ = "idea_versions"

    idea_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.ideas.id"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    change_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class VerdictRow(Base):
    __tablename__ = "verdicts"
    __table_args__ = (Index("ix_verdicts_idea_version", "idea_id", "version"),)

    # A counter, so "the latest verdict" is simply the highest id.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.ideas.id"))
    version: Mapped[int] = mapped_column(Integer)
    run_id: Mapped[str] = mapped_column(String(64), default="")
    verdict: Mapped[str] = mapped_column(String(30))
    stability: Mapped[str] = mapped_column(String(20))
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)  # the full `Verdict`
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DimensionScoreRow(Base):
    __tablename__ = "dimension_scores"

    verdict_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.verdicts.id"), primary_key=True)
    dimension: Mapped[str] = mapped_column(String(30), primary_key=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    idea_id: Mapped[str | None] = mapped_column(ForeignKey(f"{SCHEMA}.ideas.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30))
    state: Mapped[str] = mapped_column(String(60), default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)  # the full `RunStatus`
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RunStep(Base):
    __tablename__ = "run_steps"

    run_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.runs.id"), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    input_hash: Mapped[str] = mapped_column(String(128))
    output: Mapped[Any] = mapped_column(JSON, nullable=True)


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.runs.id"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    decision: Mapped[str] = mapped_column(String(20))
    estimate_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Conversation(Base):
    __tablename__ = "conversations"

    idea_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.ideas.id"), primary_key=True)
    turns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
