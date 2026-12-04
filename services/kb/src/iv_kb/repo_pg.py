"""Postgres (schema `kb`) behind the Repository interface, with psycopg 3.

One connection, guarded by a lock: the service calls the repository from worker threads and
every method is one short transaction. A broken connection is dropped and reopened on the next call.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from ivcommon.schemas import CardSource, IdeaCard, IngestionRun, RawItem

from .interfaces import Chunk, KBStatsFull, StoredRaw
from .memory import raw_fingerprint

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
SCHEMA_LOCK = 7_262_001  # advisory lock: two pods starting together do not race on CREATE
PAGE = 500
CARD_COLUMNS = (
    "id, name, summary, problem, customer, niche_tags, stage, funding_usd, source, url, "
    "published_at, fetched_at, text, kind, niche_id, signals"
)
PLATFORMS = "(SELECT card_id, platform FROM kb.card_sources UNION SELECT id, source FROM kb.cards) AS p"


def _dsn(url: str) -> str:
    """psycopg wants `postgresql://`; drop a SQLAlchemy driver suffix such as `+psycopg`."""
    return re.sub(r"^postgres(?:ql)?\+\w+://", "postgresql://", url)


def _json(value: Any) -> str:
    """JSON text for a jsonb parameter. Postgres rejects NUL, so it is removed."""
    return json.dumps(value, default=str).replace("\\u0000", "")


class PgRepository:
    def __init__(self, database_url: str) -> None:
        self._dsn = _dsn(database_url)
        self._conn: Any = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ plumbing
    @contextmanager
    def _tx(self) -> Iterator[Any]:
        import psycopg
        from psycopg.rows import dict_row

        with self._lock:
            if self._conn is None or self._conn.closed or self._conn.broken:
                self._conn = psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row, connect_timeout=5)
            try:
                with self._conn.transaction():
                    yield self._conn
            except (psycopg.OperationalError, psycopg.InterfaceError):
                try:
                    self._conn.close()
                finally:
                    self._conn = None
                raise

    def init(self) -> None:
        with self._tx() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
            conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

    def ping(self) -> bool:
        with self._tx() as conn:
            row = conn.execute("SELECT to_regclass('kb.cards') IS NOT NULL AS ok").fetchone()
            return bool(row and row["ok"])

    # ------------------------------------------------------------------ raw items
    def add_raw(self, items: Sequence[RawItem], fetched_at: datetime) -> tuple[int, int]:
        unique = {(item.source, item.external_id): item for item in items}  # the last copy in a batch wins
        if not unique:
            return 0, 0
        sources = [key[0] for key in unique]
        external_ids = [key[1] for key in unique]
        with self._tx() as conn:
            known = {
                (row["source"], row["external_id"]): row
                for row in conn.execute(
                    "SELECT source, external_id, fingerprint, card_id FROM kb.raw_items "
                    "WHERE (source, external_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
                    (sources, external_ids),
                ).fetchall()
            }
            queue: list[tuple[Any, ...]] = []
            seen_again: list[tuple[str, str, str | None]] = []
            for key, item in unique.items():
                fingerprint = raw_fingerprint(item)
                if key in known and known[key]["fingerprint"] == fingerprint:
                    seen_again.append((key[0], key[1], known[key]["card_id"]))
                else:
                    queue.append((key[0], key[1], _json(item.model_dump(mode="json")), fingerprint, fetched_at))
            if queue:
                with conn.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO kb.raw_items (source, external_id, item, fingerprint, fetched_at, status) "
                        "VALUES (%s, %s, %s::jsonb, %s, %s, 'pending') "
                        "ON CONFLICT (source, external_id) DO UPDATE SET item = EXCLUDED.item, "
                        "fingerprint = EXCLUDED.fingerprint, fetched_at = EXCLUDED.fetched_at, "
                        "status = 'pending', processed_at = NULL",
                        queue,
                    )
            if seen_again:  # unchanged items only move the freshness of the row, its card and its source
                again_sources = [row[0] for row in seen_again]
                again_ids = [row[1] for row in seen_again]
                conn.execute(
                    "UPDATE kb.raw_items SET fetched_at = %s "
                    "WHERE (source, external_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
                    (fetched_at, again_sources, again_ids),
                )
                card_ids = sorted({row[2] for row in seen_again if row[2]})
                if card_ids:
                    conn.execute(
                        "UPDATE kb.cards SET fetched_at = GREATEST(fetched_at, %s) WHERE id = ANY(%s::text[])",
                        (fetched_at, card_ids),
                    )
                    conn.execute(
                        "UPDATE kb.card_sources SET fetched_at = %s WHERE card_id = ANY(%s::text[]) "
                        "AND (platform, external_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
                        (fetched_at, card_ids, again_sources, again_ids),
                    )
        return len(items), len(queue)

    def pending_raw(self, limit: int) -> list[StoredRaw]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT item, fetched_at FROM kb.raw_items WHERE status = 'pending' ORDER BY seq LIMIT %s", (limit,)
            ).fetchall()
        return [StoredRaw(RawItem.model_validate(row["item"]), row["fetched_at"]) for row in rows]

    def mark_raw(self, source: str, external_id: str, status: str, card_id: str | None) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE kb.raw_items SET status = %s, card_id = %s, processed_at = now() "
                "WHERE source = %s AND external_id = %s",
                (status, card_id, source, external_id),
            )

    # ------------------------------------------------------------------ cards
    @staticmethod
    def _cards(conn: Any, rows: list[dict[str, Any]]) -> list[IdeaCard]:
        """Card rows plus their sources, in the order of `rows`."""
        sources: dict[str, list[CardSource]] = {}
        if rows:
            for row in conn.execute(
                "SELECT card_id, platform, url, external_id, fetched_at FROM kb.card_sources "
                "WHERE card_id = ANY(%s::text[]) ORDER BY card_id, fetched_at NULLS LAST, platform, url",
                ([row["id"] for row in rows],),
            ).fetchall():
                sources.setdefault(row["card_id"], []).append(CardSource.model_validate(row))
        return [IdeaCard.model_validate({**row, "sources": sources.get(row["id"], [])}) for row in rows]

    def get_cards(self, card_ids: Iterable[str]) -> dict[str, IdeaCard]:
        ids = sorted(set(card_ids))
        if not ids:
            return {}
        with self._tx() as conn:
            rows = conn.execute(f"SELECT {CARD_COLUMNS} FROM kb.cards WHERE id = ANY(%s::text[])", (ids,)).fetchall()
            return {card.id: card for card in self._cards(conn, rows)}

    def upsert_card(self, card: IdeaCard, canonical_key: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO kb.cards (id, canonical_key, name, summary, problem, customer, niche_tags, stage, "
                "funding_usd, source, url, published_at, fetched_at, text, kind, niche_id, signals) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                "ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, summary = EXCLUDED.summary, "
                "problem = EXCLUDED.problem, customer = EXCLUDED.customer, niche_tags = EXCLUDED.niche_tags, "
                "stage = EXCLUDED.stage, funding_usd = EXCLUDED.funding_usd, source = EXCLUDED.source, "
                "url = EXCLUDED.url, published_at = EXCLUDED.published_at, fetched_at = EXCLUDED.fetched_at, "
                "text = EXCLUDED.text, kind = EXCLUDED.kind, "
                "niche_id = COALESCE(EXCLUDED.niche_id, kb.cards.niche_id), signals = EXCLUDED.signals, "
                "updated_at = now()",
                (card.id, canonical_key, card.name, card.summary, card.problem, card.customer,
                 _json(card.niche_tags), card.stage, card.funding_usd, card.source, card.url, card.published_at,
                 card.fetched_at, card.text.replace("\x00", ""), card.kind, card.niche_id, _json(card.signals)),
            )
            if card.sources:
                with conn.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO kb.card_sources (card_id, platform, url, external_id, fetched_at) "
                        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (card_id, platform, url) DO UPDATE SET "
                        "fetched_at = GREATEST(kb.card_sources.fetched_at, EXCLUDED.fetched_at), "
                        "external_id = COALESCE(EXCLUDED.external_id, kb.card_sources.external_id)",
                        [(card.id, s.platform, s.url, s.external_id, s.fetched_at) for s in card.sources],
                    )

    def list_cards(self, offset: int, limit: int, kind: str | None = None) -> tuple[list[IdeaCard], int]:
        with self._tx() as conn:
            total = conn.execute(
                "SELECT count(*) AS n FROM kb.cards WHERE (%s::text IS NULL OR kind = %s)", (kind, kind)
            ).fetchone()["n"]
            rows = conn.execute(
                f"SELECT {CARD_COLUMNS} FROM kb.cards WHERE (%s::text IS NULL OR kind = %s) "
                "ORDER BY id OFFSET %s LIMIT %s",
                (kind, kind, offset, limit),
            ).fetchall()
            return self._cards(conn, rows), int(total)

    def list_card_ids(self, offset: int, limit: int) -> tuple[list[str], int]:
        with self._tx() as conn:
            total = conn.execute("SELECT count(*) AS n FROM kb.cards").fetchone()["n"]
            rows = conn.execute("SELECT id FROM kb.cards ORDER BY id OFFSET %s LIMIT %s", (offset, limit)).fetchall()
            return [row["id"] for row in rows], int(total)

    def iter_cards(self) -> Iterator[tuple[str, IdeaCard]]:
        last = ""
        while True:
            with self._tx() as conn:
                rows = conn.execute(
                    f"SELECT canonical_key, {CARD_COLUMNS} FROM kb.cards WHERE id > %s ORDER BY id LIMIT %s",
                    (last, PAGE),
                ).fetchall()
                cards = self._cards(conn, rows)
            if not rows:
                return
            for row, card in zip(rows, cards, strict=True):
                yield row["canonical_key"], card
            last = rows[-1]["id"]

    def set_niches(self, assignments: dict[str, str]) -> list[str]:
        if not assignments:
            return []
        with self._tx() as conn:
            rows = conn.execute(
                "UPDATE kb.cards AS c SET niche_id = v.niche_id, updated_at = now() "
                "FROM unnest(%s::text[], %s::text[]) AS v(card_id, niche_id) WHERE c.id = v.card_id RETURNING c.id",
                (list(assignments), list(assignments.values())),
            ).fetchall()
            return [row["id"] for row in rows]

    # ------------------------------------------------------------------ chunks
    def replace_chunks(self, card_id: str, chunks: Sequence[Chunk]) -> list[str]:
        with self._tx() as conn:
            stale = conn.execute(
                "DELETE FROM kb.chunks WHERE card_id = %s AND NOT (evidence_id = ANY(%s::text[])) "
                "RETURNING evidence_id",
                (card_id, [chunk.evidence_id for chunk in chunks]),
            ).fetchall()
            if chunks:
                with conn.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO kb.chunks (evidence_id, card_id, n, text) VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT (evidence_id) DO UPDATE SET n = EXCLUDED.n, text = EXCLUDED.text",
                        [(c.evidence_id, c.card_id, c.n, c.text.replace("\x00", "")) for c in chunks],
                    )
            return [row["evidence_id"] for row in stale]

    def get_chunks(self, evidence_ids: Iterable[str]) -> dict[str, Chunk]:
        ids = sorted(set(evidence_ids))
        if not ids:
            return {}
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT evidence_id, card_id, n, text FROM kb.chunks WHERE evidence_id = ANY(%s::text[])", (ids,)
            ).fetchall()
        return {row["evidence_id"]: Chunk(row["evidence_id"], row["card_id"], row["n"], row["text"]) for row in rows}

    # ------------------------------------------------------------------ runs and stats
    def add_run(self, run: IngestionRun, started_at: datetime, finished_at: datetime) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO kb.ingestion_runs (run_id, source, seen, added, merged, dropped, chunks, "
                "started_at, finished_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (run_id) DO NOTHING",
                (run.run_id, run.source, run.seen, run.added, run.merged, run.dropped, run.chunks,
                 started_at, finished_at),
            )

    def stats(self) -> KBStatsFull:
        with self._tx() as conn:
            totals = conn.execute(
                "SELECT count(*) AS cards, count(*) FILTER (WHERE kind = 'product') AS product_cards, "
                "count(niche_id) AS cards_with_niche, max(fetched_at) AS newest_fetched_at, "
                "min(fetched_at) AS oldest_fetched_at, max(published_at) AS newest_published_at, "
                "min(published_at) AS oldest_published_at FROM kb.cards"
            ).fetchone()

            def grouped(sql: str) -> dict[str, int]:
                return {str(row["k"]): int(row["n"]) for row in conn.execute(sql).fetchall()}

            def scalar(sql: str) -> Any:
                return conn.execute(sql).fetchone()["v"]

            return KBStatsFull(
                **totals,
                chunks=int(scalar("SELECT count(*) AS v FROM kb.chunks")),
                by_source=grouped("SELECT source AS k, count(*) AS n FROM kb.cards GROUP BY source"),
                by_kind=grouped("SELECT kind AS k, count(*) AS n FROM kb.cards GROUP BY kind"),
                by_platform=grouped(
                    f"SELECT platform AS k, count(DISTINCT card_id) AS n FROM {PLATFORMS} GROUP BY platform"
                ),
                multi_platform_cards=int(scalar(
                    f"SELECT count(*) AS v FROM (SELECT card_id FROM {PLATFORMS} GROUP BY card_id "
                    "HAVING count(DISTINCT platform) > 1) AS m"
                )),
                pending_raw=int(scalar("SELECT count(*) AS v FROM kb.raw_items WHERE status = 'pending'")),
                last_ingestion_at=scalar("SELECT max(finished_at) AS v FROM kb.ingestion_runs"),
            )
