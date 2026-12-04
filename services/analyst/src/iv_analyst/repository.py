"""Storage for niches, monthly stats and gaps (Postgres schema `analyst`).

`Repository` is the interface the service uses. `SqlRepository` is the real one;
`MemoryRepository` is used in tests and local runs.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    insert,
    select,
    text,
)

from ivcommon.schemas import Gap, Niche, NichePoint

SCHEMA = "analyst"


class Repository(ABC):
    @abstractmethod
    async def init(self) -> None:
        """Create the schema and tables if they are missing. Safe to call again."""

    @abstractmethod
    async def ping(self) -> bool: ...

    @abstractmethod
    async def replace_all(self, niches: list[Niche], series: dict[str, list[NichePoint]], gaps: list[Gap]) -> None:
        """Swap in the result of one recompute, all or nothing."""

    @abstractmethod
    async def list_niches(self) -> list[Niche]: ...

    @abstractmethod
    async def get_niche(self, niche_id: str) -> Niche | None: ...

    @abstractmethod
    async def get_series(self, niche_id: str) -> list[NichePoint]: ...

    @abstractmethod
    async def list_gaps(self, niche_ids: list[str] | None, limit: int) -> list[Gap]: ...


class MemoryRepository(Repository):
    def __init__(self) -> None:
        self.niches: list[Niche] = []
        self.series: dict[str, list[NichePoint]] = {}
        self.gaps: list[Gap] = []

    async def init(self) -> None:
        return None

    async def ping(self) -> bool:
        return True

    async def replace_all(self, niches: list[Niche], series: dict[str, list[NichePoint]], gaps: list[Gap]) -> None:
        self.niches = [niche.model_copy() for niche in niches]
        self.series = {niche_id: list(points) for niche_id, points in series.items()}
        self.gaps = [gap.model_copy() for gap in gaps]

    async def list_niches(self) -> list[Niche]:
        return sorted(self.niches, key=lambda niche: (-niche.size, niche.id))

    async def get_niche(self, niche_id: str) -> Niche | None:
        return next((niche for niche in self.niches if niche.id == niche_id), None)

    async def get_series(self, niche_id: str) -> list[NichePoint]:
        return sorted(self.series.get(niche_id, []), key=lambda point: point.month)

    async def list_gaps(self, niche_ids: list[str] | None, limit: int) -> list[Gap]:
        wanted = [gap for gap in self.gaps if not niche_ids or gap.niche_id in niche_ids]
        return sorted(wanted, key=lambda gap: (-gap.score, gap.id))[:limit]


metadata = MetaData(schema=SCHEMA)

niches_table = Table(
    "niches",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("size", Integer, nullable=False, default=0),
    Column("trend_slope", Float, nullable=False, default=0.0),
    Column("trend_label", String(16), nullable=False, default="flat"),
    Column("top_terms", JSON, nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False),
)
niche_stats_table = Table(
    "niche_stats",
    metadata,
    Column("niche_id", String(32), primary_key=True),
    Column("month", String(7), primary_key=True),
    Column("launches", Integer, nullable=False, default=0),
    Column("mentions", Integer, nullable=False, default=0),
)
gaps_table = Table(
    "gaps",
    metadata,
    Column("id", String(48), primary_key=True),
    Column("niche_id", String(32), nullable=False, index=True),
    Column("niche_name", String(200), nullable=False, default=""),
    Column("description", Text, nullable=False),
    Column("evidence_ids", JSON, nullable=False),
    Column("complaint_count", Integer, nullable=False, default=0),
    Column("supply_count", Integer, nullable=False, default=0),
    Column("score", Float, nullable=False, default=0.0),
)


def _driver_url(url: str) -> str:
    """Settings carry a plain postgresql:// URL. SQLAlchemy needs the driver named."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def _niche(row: Any) -> Niche:
    return Niche(
        id=row.id, name=row.name, size=row.size, trend_slope=row.trend_slope,
        trend_label=row.trend_label, top_terms=list(row.top_terms or []),
    )


def _gap(row: Any) -> Gap:
    return Gap(
        id=row.id, niche_id=row.niche_id, niche_name=row.niche_name, description=row.description,
        evidence_ids=list(row.evidence_ids or []), complaint_count=row.complaint_count,
        supply_count=row.supply_count, score=row.score,
    )


class SqlRepository(Repository):
    """SQLAlchemy Core over a synchronous engine. Calls run in a worker thread so the event loop stays free."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @classmethod
    def from_url(cls, url: str) -> SqlRepository:
        target = _driver_url(url)
        connect_args = {"connect_timeout": 5} if target.startswith("postgresql") else {}  # /ready must answer quickly
        return cls(create_engine(target, pool_pre_ping=True, pool_size=3, max_overflow=2, connect_args=connect_args))

    # ------------------------------------------------------------------ blocking calls
    def _init(self) -> None:
        with self.engine.begin() as connection:
            if self.engine.dialect.name == "postgresql":
                connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
            metadata.create_all(connection, checkfirst=True)

    def _ping(self) -> bool:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True

    def _replace_all(self, niches: list[Niche], series: dict[str, list[NichePoint]], gaps: list[Gap]) -> None:
        now = datetime.now(UTC)
        niche_rows = [
            {**niche.model_dump(exclude={"similarity"}), "computed_at": now} for niche in niches
        ]
        stat_rows = [
            {"niche_id": niche_id, **point.model_dump()} for niche_id, points in series.items() for point in points
        ]
        gap_rows = [gap.model_dump() for gap in gaps]
        with self.engine.begin() as connection:  # one transaction: readers never see a half-written result
            for table in (gaps_table, niche_stats_table, niches_table):
                connection.execute(delete(table))
            if niche_rows:
                connection.execute(insert(niches_table), niche_rows)
            if stat_rows:
                connection.execute(insert(niche_stats_table), stat_rows)
            if gap_rows:
                connection.execute(insert(gaps_table), gap_rows)

    def _list_niches(self) -> list[Niche]:
        query = select(niches_table).order_by(niches_table.c.size.desc(), niches_table.c.id)
        with self.engine.connect() as connection:
            return [_niche(row) for row in connection.execute(query)]

    def _get_niche(self, niche_id: str) -> Niche | None:
        with self.engine.connect() as connection:
            row = connection.execute(select(niches_table).where(niches_table.c.id == niche_id)).first()
        return _niche(row) if row else None

    def _get_series(self, niche_id: str) -> list[NichePoint]:
        query = (
            select(niche_stats_table)
            .where(niche_stats_table.c.niche_id == niche_id)
            .order_by(niche_stats_table.c.month)
        )
        with self.engine.connect() as connection:
            return [
                NichePoint(month=row.month, launches=row.launches, mentions=row.mentions)
                for row in connection.execute(query)
            ]

    def _list_gaps(self, niche_ids: list[str] | None, limit: int) -> list[Gap]:
        query = select(gaps_table).order_by(gaps_table.c.score.desc(), gaps_table.c.id).limit(limit)
        if niche_ids:
            query = query.where(gaps_table.c.niche_id.in_(niche_ids))
        with self.engine.connect() as connection:
            return [_gap(row) for row in connection.execute(query)]

    # ------------------------------------------------------------------ interface
    async def init(self) -> None:
        await asyncio.to_thread(self._init)

    async def ping(self) -> bool:
        return await asyncio.to_thread(self._ping)

    async def replace_all(self, niches: list[Niche], series: dict[str, list[NichePoint]], gaps: list[Gap]) -> None:
        await asyncio.to_thread(self._replace_all, niches, series, gaps)

    async def list_niches(self) -> list[Niche]:
        return await asyncio.to_thread(self._list_niches)

    async def get_niche(self, niche_id: str) -> Niche | None:
        return await asyncio.to_thread(self._get_niche, niche_id)

    async def get_series(self, niche_id: str) -> list[NichePoint]:
        return await asyncio.to_thread(self._get_series, niche_id)

    async def list_gaps(self, niche_ids: list[str] | None, limit: int) -> list[Gap]:
        return await asyncio.to_thread(self._list_gaps, niche_ids, limit)
