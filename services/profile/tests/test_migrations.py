"""Migrations: they build exactly the tables the models use, and they compile for Postgres schema `app`."""

from __future__ import annotations

import io

import fakeredis
import pytest
from alembic import command
from fastapi.testclient import TestClient
from iv_profile import db, kv
from iv_profile.main import app
from iv_profile.models import Base
from sqlalchemy import Engine, inspect

TABLES = {
    "users", "profiles", "ideas", "idea_versions", "verdicts", "dimension_scores",
    "runs", "run_steps", "approvals", "conversations",
}


def test_migrations_create_the_tables_and_columns_of_the_models(client: TestClient) -> None:
    inspector = inspect(db.engine())
    assert set(inspector.get_table_names()) - {"alembic_version"} == TABLES
    for table in Base.metadata.sorted_tables:
        migrated = {column["name"] for column in inspector.get_columns(table.name)}
        assert migrated == {column.name for column in table.columns}, table.name


def test_models_live_in_schema_app() -> None:
    assert {table.name for table in Base.metadata.sorted_tables} == TABLES
    assert {table.schema for table in Base.metadata.sorted_tables} == {"app"}


def test_migrating_twice_changes_nothing(client: TestClient, user_id: str) -> None:
    db.run_migrations(db.engine())  # what a second replica does at start-up
    assert client.get(f"/profiles/{user_id}").status_code == 200


def test_postgres_sql_creates_schema_app_and_every_table_in_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline mode prints the Postgres statements without a database: `alembic upgrade head --sql`."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://iv:not-a-real-password@postgres:5432/iv")
    config = db.alembic_config()
    config.output_buffer = io.StringIO()
    command.upgrade(config, "head", sql=True)
    sql = config.output_buffer.getvalue()

    assert "CREATE SCHEMA IF NOT EXISTS app" in sql
    assert sql.index("CREATE SCHEMA IF NOT EXISTS app") < sql.index("CREATE TABLE app.alembic_version")
    for table in TABLES:
        assert f"CREATE TABLE app.{table} (" in sql, table
    assert "CONSTRAINT uq_users_email UNIQUE (email)" in sql
    assert "FOREIGN KEY(user_id) REFERENCES app.users (id)" in sql
    assert "not-a-real-password" not in sql


def test_database_url_is_pointed_at_psycopg_3() -> None:
    assert db.normalise_url("postgresql://iv:pw@postgres:5432/iv") == "postgresql+psycopg://iv:pw@postgres:5432/iv"
    assert db.normalise_url("postgres://iv:pw@postgres:5432/iv") == "postgresql+psycopg://iv:pw@postgres:5432/iv"
    assert db.normalise_url("sqlite://") == "sqlite://"


def test_ready_needs_both_postgres_and_redis(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/health").json() == {"status": "ok", "service": "profile"}
    assert client.get("/ready").status_code == 200

    def unreachable() -> bool:
        raise ConnectionError("redis is down")

    broken = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(broken, "ping", unreachable)
    kv.configure(broken)
    assert client.get("/ready").status_code == 503

    kv.configure(fakeredis.FakeRedis(decode_responses=True))
    monkeypatch.setattr(db, "ping", unreachable)
    assert client.get("/ready").status_code == 503


def test_start_up_runs_the_migrations(engine: Engine) -> None:
    with TestClient(app) as started:  # `with` runs the service's start-up
        assert set(inspect(engine).get_table_names()) >= TABLES
        created = started.post("/users", json={"email": "sana@example.com", "password": "correct-horse-9"})
        assert created.status_code == 201


def test_start_up_can_leave_migrations_to_an_init_container(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUN_MIGRATIONS", "0")
    with TestClient(app):
        assert inspect(engine).get_table_names() == []
