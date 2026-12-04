"""Database engine, sessions and migrations.

Postgres in the cluster (psycopg 3). SQLite is accepted for tests: it has no schemas, so the
`app` schema of the models is mapped away on that engine.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ivcommon.settings import settings

from .models import SCHEMA

log = logging.getLogger("iv_profile.db")

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def normalise_url(url: str) -> str:
    """`postgresql://` means psycopg2 to SQLAlchemy. This service ships psycopg 3."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str) -> Engine:
    url = normalise_url(url)
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {SCHEMA: None}},
        )
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def configure(engine: Engine) -> None:
    """Install the engine every request uses. Called at start-up, and by tests with SQLite."""
    global _engine, _factory
    _engine = engine
    _factory = sessionmaker(bind=engine, expire_on_commit=False)


def engine() -> Engine:
    if _engine is None:
        configure(make_engine(settings.database_url))
    assert _engine is not None
    return _engine


def dispose() -> None:
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _factory = None


def get_session() -> Iterator[Session]:
    """One session per request. The service layer commits; anything left open is rolled back."""
    engine()
    assert _factory is not None
    session = _factory()
    try:
        yield session
    finally:
        session.close()


def ping() -> bool:
    with engine().connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


# --------------------------------------------------------------------------- migrations


def migrations_dir() -> Path:
    """`MIGRATIONS_DIR` if set, otherwise the `migrations` directory beside the package (image or repository)."""
    configured = os.getenv("MIGRATIONS_DIR", "")
    if configured:
        return Path(configured)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "migrations"
        if (candidate / "env.py").exists():
            return candidate
    raise RuntimeError("migrations directory not found: set MIGRATIONS_DIR")


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(migrations_dir()).replace("%", "%%"))
    return config


def run_migrations(target: Engine | None = None, attempts: int = 1, delay_s: float = 3.0) -> None:
    """`alembic upgrade head` on the service's own engine. Retries are bounded, for a database that is still starting."""
    bind = target or engine()
    for attempt in range(1, attempts + 1):
        try:
            with bind.begin() as connection:
                config = alembic_config()
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            return
        except Exception as exc:
            if attempt == attempts:
                raise
            log.warning("migration attempt %d of %d failed: %s", attempt, attempts, type(exc).__name__)
            time.sleep(delay_s)
