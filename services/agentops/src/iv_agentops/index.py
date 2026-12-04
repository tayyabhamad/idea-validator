"""The run index: one row per run with its cost, latency, status and step count.

`TraceIndex` is the repository interface. `PostgresTraceIndex` keeps the rows in schema `ops`
(tables `traces_index` and `drift_reports`); `InMemoryTraceIndex` is used by the tests and when no
database is configured. The trace files stay the source of truth: the index can be rebuilt from them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol

from pydantic import BaseModel

log = logging.getLogger("iv_agentops.index")


class RunRow(BaseModel):
    run_id: str
    cost: float = 0.0  # USD
    latency: int = 0  # milliseconds the run was working, waits for the user left out
    status: str = ""
    steps: int = 0
    started_at: datetime | None = None
    updated_at: datetime | None = None


class IndexUnavailable(RuntimeError):
    """The index could not be read or written. Trace intake goes on without it."""


class TraceIndex(Protocol):
    async def upsert(self, rows: list[RunRow]) -> None: ...

    async def recent(self, limit: int) -> list[RunRow]: ...

    async def save_drift(self, report: dict[str, Any]) -> None: ...

    async def latest_drift(self) -> dict[str, Any] | None: ...

    async def ping(self) -> bool: ...


def newest_first(rows: list[RunRow]) -> list[RunRow]:
    return sorted(rows, key=lambda row: (row.updated_at is not None, row.updated_at, row.run_id), reverse=True)


class InMemoryTraceIndex:
    def __init__(self) -> None:
        self.rows: dict[str, RunRow] = {}
        self.drift: list[dict[str, Any]] = []

    async def upsert(self, rows: list[RunRow]) -> None:
        for row in rows:
            self.rows[row.run_id] = row

    async def recent(self, limit: int) -> list[RunRow]:
        return newest_first(list(self.rows.values()))[:limit]

    async def save_drift(self, report: dict[str, Any]) -> None:
        self.drift.append(report)

    async def latest_drift(self) -> dict[str, Any] | None:
        return self.drift[-1] if self.drift else None

    async def ping(self) -> bool:
        return True


SCHEMA_SQL = (
    "CREATE SCHEMA IF NOT EXISTS ops",
    """CREATE TABLE IF NOT EXISTS ops.traces_index (
        run_id text PRIMARY KEY,
        cost double precision NOT NULL DEFAULT 0,
        latency bigint NOT NULL DEFAULT 0,
        status text NOT NULL DEFAULT '',
        steps integer NOT NULL DEFAULT 0,
        started_at timestamptz,
        updated_at timestamptz
    )""",
    "CREATE INDEX IF NOT EXISTS traces_index_updated_at ON ops.traces_index (updated_at DESC NULLS LAST)",
    """CREATE TABLE IF NOT EXISTS ops.drift_reports (
        id text PRIMARY KEY,
        created_at timestamptz NOT NULL DEFAULT now(),
        report jsonb NOT NULL
    )""",
)
UPSERT_SQL = """INSERT INTO ops.traces_index (run_id, cost, latency, status, steps, started_at, updated_at)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (run_id) DO UPDATE SET cost = EXCLUDED.cost, latency = EXCLUDED.latency, status = EXCLUDED.status,
    steps = EXCLUDED.steps, started_at = EXCLUDED.started_at, updated_at = EXCLUDED.updated_at"""
RECENT_SQL = """SELECT run_id, cost, latency, status, steps, started_at, updated_at
FROM ops.traces_index ORDER BY updated_at DESC NULLS LAST, run_id DESC LIMIT %s"""
SAVE_DRIFT_SQL = """INSERT INTO ops.drift_reports (id, created_at, report) VALUES (%s, %s::timestamptz, %s::jsonb)
ON CONFLICT (id) DO UPDATE SET created_at = EXCLUDED.created_at, report = EXCLUDED.report"""
LATEST_DRIFT_SQL = "SELECT report FROM ops.drift_reports ORDER BY created_at DESC, id DESC LIMIT 1"


def plain_dsn(url: str) -> str:
    """`postgresql+psycopg://...` (the SQLAlchemy form other services use) as a plain libpq URL."""
    return re.sub(r"^(postgres(?:ql)?)\+\w+://", r"\1://", url.strip())


def _connect(dsn: str) -> Any:
    import psycopg  # imported here so the service starts, and the tests run, without a database driver in use

    return psycopg.connect(dsn, autocommit=True, connect_timeout=5)


class PostgresTraceIndex:
    """One connection, used from a worker thread, reopened after any failure."""

    def __init__(self, url: str, connect: Callable[[str], Any] = _connect) -> None:
        self.dsn = plain_dsn(url)
        self._connect = connect
        self._conn: Any = None
        self._lock = threading.Lock()

    def _do(self, work: Callable[[Any], Any]) -> Any:
        with self._lock:
            try:
                if self._conn is None:
                    conn = self._connect(self.dsn)
                    for statement in SCHEMA_SQL:
                        conn.execute(statement)
                    self._conn = conn
                return work(self._conn)
            except Exception as exc:  # any driver or network error: drop the connection and report it
                broken, self._conn = self._conn, None
                if broken is not None:
                    try:
                        broken.close()
                    except Exception as close_exc:
                        log.debug("closing the broken connection failed: %s", close_exc)
                raise IndexUnavailable(f"{type(exc).__name__}: {exc}"[:300]) from exc

    async def upsert(self, rows: list[RunRow]) -> None:
        def work(conn: Any) -> None:
            for row in rows:
                conn.execute(UPSERT_SQL, (
                    row.run_id, row.cost, row.latency, row.status, row.steps, row.started_at, row.updated_at,
                ))

        if rows:
            await asyncio.to_thread(self._do, work)

    async def recent(self, limit: int) -> list[RunRow]:
        def work(conn: Any) -> list[RunRow]:
            names = ("run_id", "cost", "latency", "status", "steps", "started_at", "updated_at")
            return [RunRow(**dict(zip(names, record, strict=True))) for record in conn.execute(RECENT_SQL, (limit,)).fetchall()]

        rows: list[RunRow] = await asyncio.to_thread(self._do, work)
        return rows

    async def save_drift(self, report: dict[str, Any]) -> None:
        def work(conn: Any) -> None:
            conn.execute(SAVE_DRIFT_SQL, (str(report.get("id", "")), report.get("created_at"), json.dumps(report)))

        await asyncio.to_thread(self._do, work)

    async def latest_drift(self) -> dict[str, Any] | None:
        def work(conn: Any) -> dict[str, Any] | None:
            found = conn.execute(LATEST_DRIFT_SQL).fetchone()
            if found is None:
                return None
            report = found[0]
            return json.loads(report) if isinstance(report, str) else dict(report)

        latest: dict[str, Any] | None = await asyncio.to_thread(self._do, work)
        return latest

    async def ping(self) -> bool:
        try:
            await asyncio.to_thread(self._do, lambda conn: conn.execute("SELECT 1").fetchone())
        except IndexUnavailable:
            return False
        return True
