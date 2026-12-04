"""The dashboard page and the Postgres index (against a fake connection: no database in the tests)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from iv_agentops.config import OpsConfig
from iv_agentops.index import IndexUnavailable, PostgresTraceIndex, RunRow, plain_dsn
from iv_agentops.service import OpsService, default_index

# --------------------------------------------------------------------------- dashboard


async def test_dashboard_is_one_self_contained_page(client: httpx.AsyncClient) -> None:
    response = await client.get("/dashboard")
    page = response.text

    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert page.lstrip().startswith("<!DOCTYPE html>") and page.count("<script>") == 1 and page.count("<style>") == 1
    # nothing is loaded from anywhere: no external script, stylesheet, font, image or import
    for loader in ("<script src", "<link", "<img", "<iframe", "@import", "url(", "@font-face", "src="):
        assert loader not in page, loader
    assert re.findall(r"https?://[^\s\"']+", page) == ["http://www.w3.org/2000/svg"]  # the SVG namespace, not a request


async def test_dashboard_reads_summary_and_drift_and_refreshes(client: httpx.AsyncClient, ops: OpsService) -> None:
    page = (await client.get("/dashboard")).text

    assert 'load("summary"' in page and 'load("drift/latest"' in page  # relative: also works behind a path prefix
    assert "var REFRESH_MS = 5000;" in page and "setInterval(refresh, REFRESH_MS)" in page
    assert "createElementNS" in page and "<svg" not in page.split("<script>")[0]  # charts are drawn as inline SVG
    assert "innerHTML" not in page and "document.write" not in page  # trace text only enters through textContent

    ops.config = OpsConfig(refresh_seconds=2)
    assert "var REFRESH_MS = 2000;" in (await client.get("/dashboard")).text


async def test_dashboard_shows_every_figure_the_summary_gives(client: httpx.AsyncClient) -> None:
    page = (await client.get("/dashboard")).text
    summary = (await client.get("/summary")).json()

    for key in ("cost_per_verdict_usd", "cache_hit_rate", "fallbacks", "approvals", "blocked_injections", "latency",
                "recent_runs", "by_status", "by_verdict", "per_agent", "by_layer"):
        assert key in json.dumps(summary) and key in page, key
    for title in ("Cost per verdict", "Cache hit rate", "Scorer fallbacks", "Approvals", "Blocked injections",
                  "Average step latency by agent", "Runs by status", "Recent runs", "Drift"):
        assert title in page, title


# --------------------------------------------------------------------------- Postgres index


class FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.rows[0] if self.rows else None


class FakeConnection:
    def __init__(self) -> None:
        self.statements: list[tuple[str, tuple[Any, ...]]] = []
        self.answers: list[tuple[Any, ...]] = []
        self.fail = False
        self.closed = False

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> FakeCursor:
        if self.fail:
            raise RuntimeError("server closed the connection")
        self.statements.append((" ".join(sql.split()), params))
        return FakeCursor(self.answers)

    def close(self) -> None:
        self.closed = True


ROW = RunRow(run_id="run_1", cost=0.004, latency=10000, status="done", steps=20,
             started_at=datetime(2026, 12, 4, 6, 0, tzinfo=UTC), updated_at=datetime(2026, 12, 4, 6, 1, 10, tzinfo=UTC))


async def test_postgres_index_creates_its_schema_once_and_upserts_rows() -> None:
    connections: list[FakeConnection] = []

    def connect(dsn: str) -> FakeConnection:
        assert dsn == "postgresql://iv:pw@postgres:5432/iv"
        connections.append(FakeConnection())
        return connections[-1]

    index = PostgresTraceIndex("postgresql+psycopg://iv:pw@postgres:5432/iv", connect=connect)
    await index.upsert([ROW])
    await index.upsert([ROW.model_copy(update={"steps": 21})])

    assert len(connections) == 1
    sql = [statement for statement, _ in connections[0].statements]
    assert sql[0] == "CREATE SCHEMA IF NOT EXISTS ops"
    assert sql[1].startswith("CREATE TABLE IF NOT EXISTS ops.traces_index ( run_id text PRIMARY KEY, cost")
    assert any(statement.startswith("CREATE TABLE IF NOT EXISTS ops.drift_reports") for statement in sql)
    upserts = [(statement, params) for statement, params in connections[0].statements if statement.startswith("INSERT")]
    assert len(upserts) == 2 and "ON CONFLICT (run_id) DO UPDATE SET" in upserts[0][0]
    assert upserts[0][1] == ("run_1", 0.004, 10000, "done", 20, ROW.started_at, ROW.updated_at)
    assert upserts[1][1][4] == 21


async def test_postgres_index_reads_rows_and_drift_reports() -> None:
    connection = FakeConnection()
    index = PostgresTraceIndex("postgresql://x", connect=lambda dsn: connection)

    connection.answers = [("run_1", 0.004, 10000, "done", 20, ROW.started_at, ROW.updated_at)]
    assert await index.recent(5) == [ROW]
    assert connection.statements[-1][1] == (5,) and "ORDER BY updated_at DESC" in connection.statements[-1][0]

    report = {"id": "drift-20261204T061000Z", "created_at": "2026-12-04T06:10:00+00:00", "status": "ok"}
    await index.save_drift(report)
    assert connection.statements[-1][1] == (report["id"], report["created_at"], json.dumps(report))
    connection.answers = [(json.dumps(report),)]
    assert await index.latest_drift() == report
    connection.answers = [(report,)]  # psycopg hands jsonb back as a dict
    assert await index.latest_drift() == report
    connection.answers = []
    assert await index.latest_drift() is None and await index.ping() is True


async def test_postgres_index_reports_a_failure_and_reconnects() -> None:
    connections: list[FakeConnection] = []

    def connect(dsn: str) -> FakeConnection:
        connections.append(FakeConnection())
        return connections[-1]

    index = PostgresTraceIndex("postgresql://x", connect=connect)
    await index.upsert([ROW])
    connections[0].fail = True

    with pytest.raises(IndexUnavailable, match="server closed the connection"):
        await index.upsert([ROW])
    assert connections[0].closed
    await index.upsert([ROW])  # a new connection, with the schema statements again

    assert len(connections) == 2 and connections[1].statements[0][0] == "CREATE SCHEMA IF NOT EXISTS ops"

    def refuse(dsn: str) -> FakeConnection:
        raise OSError("connection refused")

    down = PostgresTraceIndex("postgresql://x", connect=refuse)
    assert await down.ping() is False
    with pytest.raises(IndexUnavailable, match="connection refused"):
        await down.recent(1)


def test_the_index_is_postgres_only_when_a_database_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert type(default_index()).__name__ == "InMemoryTraceIndex"
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://iv:pw@postgres:5432/iv")
    index = default_index()
    assert isinstance(index, PostgresTraceIndex) and index.dsn == "postgresql://iv:pw@postgres:5432/iv"
    assert plain_dsn("postgres://a/b") == "postgres://a/b" and plain_dsn(" postgresql://a/b ") == "postgresql://a/b"
