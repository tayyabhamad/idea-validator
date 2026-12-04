"""Snapshot export and import: cards and their sources survive a round trip into an empty knowledge base."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from iv_kb.kb import KnowledgeBase
from iv_kb.snapshot import FORMAT, export_snapshot, import_snapshot

from ivcommon.schemas import RawItem, SearchRequest


def dump(kb: KnowledgeBase) -> list[tuple[str, dict[str, object]]]:
    return [(key, card.model_dump(mode="json")) for key, card in kb.repo.iter_cards()]


def test_round_trip(kb: KnowledgeBase, make_kb: Callable[..., KnowledgeBase], items: list[RawItem], tmp_path: Path) -> None:
    kb.add_raw(items)
    kb.ingest()
    kb.set_niches({card_id: "n_1" for card_id in kb.repo.list_card_ids(0, 2)[0]})
    file = tmp_path / "kb.jsonl.gz"
    assert export_snapshot(kb.repo, file) == 4

    with gzip.open(file, "rt", encoding="utf-8") as stream:
        lines = [json.loads(line) for line in stream]
    assert lines[0]["format"] == FORMAT and len(lines) == 5
    assert {"canonical_key", "card"} == set(lines[1])

    restored = make_kb()
    assert import_snapshot(restored, file) == (4, kb.stats().chunks)
    assert dump(restored) == dump(kb)  # same cards, keys, sources, niches
    assert set(restored.repo.chunks) == set(kb.repo.chunks)  # type: ignore[attr-defined]
    assert restored.index.count() == kb.index.count()
    assert restored.stats().multi_platform_cards == 2

    query = SearchRequest(query="kubernetes cost dashboard", top_k=3)
    assert [i.evidence_id for i in restored.search(query).items] == [i.evidence_id for i in kb.search(query).items]


def test_import_twice_changes_nothing(kb: KnowledgeBase, make_kb: Callable[..., KnowledgeBase], items: list[RawItem],
                                      tmp_path: Path) -> None:
    kb.add_raw(items)
    kb.ingest()
    file = tmp_path / "kb.jsonl.gz"
    export_snapshot(kb.repo, file)
    restored = make_kb()
    import_snapshot(restored, file)
    before = (dump(restored), restored.index.count(), restored.stats().chunks)
    import_snapshot(restored, file)
    assert (dump(restored), restored.index.count(), restored.stats().chunks) == before


def test_ingestion_continues_on_an_imported_snapshot(
    kb: KnowledgeBase, make_kb: Callable[..., KnowledgeBase], items: list[RawItem], tmp_path: Path
) -> None:
    kb.add_raw(items[:1])
    kb.ingest()
    file = tmp_path / "kb.jsonl.gz"
    export_snapshot(kb.repo, file)
    restored = make_kb()
    import_snapshot(restored, file)
    restored.add_raw(items[:2])  # the item behind the imported card, and the same product on another platform
    run = restored.ingest()
    assert (run.added, run.merged) == (0, 2) and restored.stats().cards == 1


def test_a_file_that_is_not_a_snapshot_is_refused(kb: KnowledgeBase, tmp_path: Path) -> None:
    file = tmp_path / "other.jsonl.gz"
    with gzip.open(file, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps({"id": "card_1"}) + "\n")
    with pytest.raises(ValueError, match="not a iv-kb-snapshot"):
        import_snapshot(kb, file)
