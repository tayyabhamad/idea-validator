"""Alembic environment for the profile service.

Self-contained on purpose (no project imports), so `alembic upgrade head` works from an init
container as well as from the service's own start-up, which hands over an open connection.
"""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool, text

SCHEMA = "app"
# Any constant works: it only has to be the same for every replica that migrates at start-up.
MIGRATION_LOCK_ID = 771_204_001

config = context.config


def database_url() -> str:
    url = config.get_main_option("sqlalchemy.url") or os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def run_offline() -> None:
    """`alembic upgrade head --sql`: print the statements instead of running them."""
    url = database_url()
    is_postgres = url.startswith("postgresql")
    context.configure(
        url=url,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema=SCHEMA if is_postgres else None,
    )
    with context.begin_transaction():
        if is_postgres:
            context.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        context.run_migrations()


def _run(connection) -> None:  # type: ignore[no-untyped-def]
    is_postgres = connection.dialect.name == "postgresql"
    if is_postgres:
        # Two replicas starting together must not both create the tables.
        connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": MIGRATION_LOCK_ID})
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
    context.configure(connection=connection, version_table_schema=SCHEMA if is_postgres else None)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:  # the service passes its own connection and commits it
        _run(connection)
        return
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    try:
        with engine.begin() as own:
            _run(own)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
