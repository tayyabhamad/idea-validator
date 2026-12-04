"""PgRepository against a recording fake connection.

No Postgres runs in unit tests, so this cannot prove the SQL is valid. It does prove that every
statement gets as many parameters as it has placeholders, that rows are mapped to the right
models, and that a broken connection is dropped and reopened.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, date, datetime
from typing import Any

import psycopg
import pytest
from iv_kb.interfaces import Chunk
from iv_kb.memory import raw_fingerprint
from iv_kb.repo_pg import PgRepository

from ivcommon.schemas import CardSource, IdeaCard, IngestionRun, RawItem

NOW = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)
CARD_ROW = {
    "id": "card_0000aaaa", "name": "Foo", "summary": "s", "problem": "p", "customer": "c",
    "niche_tags": ["fintech"], "stage": "launched", "funding_usd": None, "source": "hn",
    "url": "https://foo.dev", "published_at": date(2026, 1, 2), "fetched_at": NOW, "text": "t",
    "kind": "product", "niche_id": "n_1", "signals": {"points": 3.0},
}
SOURCE_ROW = {"card_id": "card_0000aaaa", "platform": "hn", "url": "https://foo.dev", "external_id": "1",
              "fetched_at": NOW}


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def fetchall(self) -> list[dict[str, Any]]:
        return self.rows

    def fetchone(self) -> dict[str, Any] | None:
        return self.rows[0] if self.rows else None


class FakeConnection:
    """Records statements. `answers` maps a piece of SQL to the row lists returned, in call order."""

    closed = False
    broken = False

    def __init__(self, answers: dict[str, list[list[dict[str, Any]]]]) -> None:
        self.answers = answers
        self.statements: list[tuple[str, Any]] = []
        self.fail_next = False

    def transaction(self) -> Any:
        return contextlib.nullcontext()

    def cursor(self) -> Any:
        return contextlib.nullcontext(self)

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        for row in rows:
            self.execute(sql, row)

    def execute(self, sql: str, params: Any = None) -> FakeResult:
        if self.fail_next:
            self.fail_next = False
            raise psycopg.OperationalError("server closed the connection")
        assert sql.count("%s") == len(params or ()), f"placeholders and parameters differ: {sql}"
        self.statements.append((sql, params))
        for needle, queue in self.answers.items():
            if needle in sql:
                return FakeResult(queue.pop(0) if len(queue) > 1 else queue[0])
        return FakeResult([])

    def close(self) -> None:
        self.closed = True

    def ran(self, needle: str) -> int:
        return sum(needle in sql for sql, _ in self.statements)


@pytest.fixture
def connect(monkeypatch: pytest.MonkeyPatch) -> Any:
    opened: list[FakeConnection] = []

    def start(answers: dict[str, list[list[dict[str, Any]]]] | None = None) -> tuple[PgRepository, FakeConnection]:
        def fake_connect(dsn: str, **options: Any) -> FakeConnection:
            assert dsn == "postgresql://iv:iv@postgres:5432/iv" and options["autocommit"] is True
            opened.append(FakeConnection(answers or {}))
            return opened[-1]

        monkeypatch.setattr(psycopg, "connect", fake_connect)
        repo = PgRepository("postgresql+psycopg://iv:iv@postgres:5432/iv")
        repo.ping()
        return repo, opened[-1]

    start.opened = opened  # type: ignore[attr-defined]
    return start


def test_init_runs_the_schema_file_under_an_advisory_lock(connect: Any) -> None:
    repo, conn = connect({"to_regclass": [[{"ok": True}]]})
    assert repo.ping() is True
    repo.init()
    assert conn.ran("pg_advisory_xact_lock") == 1 and conn.ran("CREATE TABLE IF NOT EXISTS kb.cards") == 1


def test_add_raw_queues_new_and_changed_items_and_refreshes_unchanged_ones(connect: Any) -> None:
    same = RawItem(source="hn", external_id="1", title="Same", url="https://same.dev")
    changed = RawItem(source="hn", external_id="2", title="Changed", url="https://changed.dev", text="new text")
    new = RawItem(source="yc", external_id="3", title="New", url="https://new.dev")
    known = [
        {"source": "hn", "external_id": "1", "fingerprint": raw_fingerprint(same), "card_id": "card_0000aaaa"},
        {"source": "hn", "external_id": "2", "fingerprint": "old", "card_id": "card_0000bbbb"},
    ]
    repo, conn = connect({"SELECT source, external_id, fingerprint": [known]})
    assert repo.add_raw([same, changed, new], NOW) == (3, 2)
    assert conn.ran("INSERT INTO kb.raw_items") == 2
    assert conn.ran("UPDATE kb.raw_items SET fetched_at") == 1
    assert conn.ran("UPDATE kb.cards SET fetched_at = GREATEST") == 1
    assert conn.ran("UPDATE kb.card_sources SET fetched_at") == 1
    touched = next(params for sql, params in conn.statements if "UPDATE kb.cards SET fetched_at" in sql)
    assert touched == (NOW, ["card_0000aaaa"])
    assert repo.add_raw([], NOW) == (0, 0)


def test_pending_raw_and_mark(connect: Any) -> None:
    item = RawItem(source="hn", external_id="1", title="Foo", url="https://foo.dev", published_at=date(2026, 1, 2))
    repo, conn = connect({"WHERE status = 'pending' ORDER BY seq": [[{"item": item.model_dump(mode="json"),
                                                                       "fetched_at": NOW}]]})
    pending = repo.pending_raw(10)
    assert pending[0].item == item and pending[0].fetched_at == NOW
    repo.mark_raw("hn", "1", "added", "card_0000aaaa")
    assert conn.statements[-1][1] == ("added", "card_0000aaaa", "hn", "1")


def test_cards_are_read_with_their_sources(connect: Any) -> None:
    repo, _ = connect({
        "FROM kb.card_sources": [[SOURCE_ROW]],
        "count(*) AS n FROM kb.cards": [[{"n": 1}]],
        "SELECT id FROM kb.cards": [[{"id": "card_0000aaaa"}]],
        "FROM kb.cards WHERE id >": [[{**CARD_ROW, "canonical_key": "foo.dev"}], []],
        "FROM kb.cards": [[CARD_ROW]],
    })
    card = repo.get_cards(["card_0000aaaa"])["card_0000aaaa"]
    assert card.name == "Foo" and card.niche_tags == ["fintech"] and card.signals == {"points": 3.0}
    assert card.sources == [CardSource(platform="hn", url="https://foo.dev", external_id="1", fetched_at=NOW)]
    assert repo.get_cards([]) == {}
    assert repo.list_cards(0, 10, "product") == ([card], 1)
    assert repo.list_card_ids(0, 10) == (["card_0000aaaa"], 1)
    assert list(repo.iter_cards()) == [("foo.dev", card)]


def test_writes(connect: Any) -> None:
    repo, conn = connect({
        "RETURNING c.id": [[{"id": "card_0000aaaa"}]],
        "RETURNING evidence_id": [[{"evidence_id": "card_0000aaaa#c2"}]],
        "FROM kb.chunks WHERE evidence_id": [[{"evidence_id": "card_0000aaaa#c0", "card_id": "card_0000aaaa",
                                              "n": 0, "text": "Foo."}]],
    })
    card = IdeaCard.model_validate({**CARD_ROW, "sources": [SOURCE_ROW]})
    repo.upsert_card(card, "foo.dev")
    assert conn.ran("INSERT INTO kb.cards") == 1 and conn.ran("INSERT INTO kb.card_sources") == 1
    assert repo.set_niches({"card_0000aaaa": "n_2", "card_gone": "n_2"}) == ["card_0000aaaa"]
    assert repo.set_niches({}) == []
    chunk = Chunk("card_0000aaaa#c0", "card_0000aaaa", 0, "Foo.")
    assert repo.replace_chunks("card_0000aaaa", [chunk]) == ["card_0000aaaa#c2"]
    assert repo.get_chunks(["card_0000aaaa#c0"]) == {"card_0000aaaa#c0": chunk}
    repo.add_run(IngestionRun(run_id="ing_1", seen=3, added=2, merged=1), NOW, NOW)
    assert conn.statements[-1][1][:7] == ("ing_1", "all", 3, 2, 1, 0, 0)


def test_stats(connect: Any) -> None:
    totals = {"cards": 4, "product_cards": 3, "cards_with_niche": 1, "newest_fetched_at": NOW,
              "oldest_fetched_at": NOW, "newest_published_at": date(2026, 5, 2), "oldest_published_at": date(2025, 6, 1)}
    repo, _ = connect({
        "count(*) FILTER": [[totals]],
        "FROM kb.chunks": [[{"v": 11}]],
        "GROUP BY source": [[{"k": "hn", "n": 3}, {"k": "github", "n": 1}]],
        "GROUP BY kind": [[{"k": "product", "n": 3}, {"k": "complaint", "n": 1}]],
        "HAVING count(DISTINCT platform) > 1": [[{"v": 2}]],
        "GROUP BY platform": [[{"k": "hn", "n": 3}, {"k": "yc", "n": 1}]],
        "status = 'pending'": [[{"v": 5}]],
        "max(finished_at)": [[{"v": NOW}]],
    })
    stats = repo.stats()
    assert (stats.cards, stats.product_cards, stats.chunks, stats.pending_raw) == (4, 3, 11, 5)
    assert stats.by_source == {"hn": 3, "github": 1} and stats.by_kind == {"product": 3, "complaint": 1}
    assert stats.by_platform == {"hn": 3, "yc": 1} and stats.multi_platform_cards == 2
    assert stats.oldest_published_at == date(2025, 6, 1) and stats.last_ingestion_at == NOW


def test_a_broken_connection_is_dropped_and_reopened(connect: Any) -> None:
    repo, conn = connect({"to_regclass": [[{"ok": True}]]})
    conn.fail_next = True
    with pytest.raises(psycopg.OperationalError):
        repo.ping()
    assert conn.closed is True
    assert repo.ping() is True and len(connect.opened) == 2
