"""Cards, candidate ideas, evidence, features and the drafting loop. No network: the hosted
model is a fake, and the knowledge base is mocked with respx."""

from __future__ import annotations

import gzip
import itertools
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from iv_finetune.build_dataset import (
    assemble,
    balance,
    distribution,
    empty_cells,
    main,
    pending_rows,
    rerender,
    run_drafting,
)
from iv_finetune.candidates import form_candidates, usable_cards
from iv_finetune.cards import LocalIndex, chunk_card, fetch_cards, kb_search, read_snapshot
from iv_finetune.common import DIMENSIONS, LEVELS, PipelineError, read_jsonl, write_jsonl
from iv_finetune.prompt import load_rubric

from ivcommon.schemas import IdeaCard

# --------------------------------------------------------------------------- cards


def test_snapshot_reader_accepts_gzip_plain_cards_and_wrapped_cards(tmp_path: Path, cards: list[IdeaCard]) -> None:
    lines = [cards[0].model_dump_json(), json.dumps({"key": "k", "card": cards[1].model_dump(mode="json")}), "not json", "{}"]
    packed = tmp_path / "cards.jsonl.gz"
    with gzip.open(packed, "wt", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    plain = tmp_path / "cards.jsonl"
    plain.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert [card.id for card in read_snapshot(packed)] == [cards[0].id, cards[1].id]
    assert [card.id for card in read_snapshot(plain)] == [cards[0].id, cards[1].id]


def test_snapshot_reader_fails_clearly_on_a_missing_or_empty_file(tmp_path: Path) -> None:
    with pytest.raises(PipelineError):
        read_snapshot(tmp_path / "missing.jsonl.gz")
    (tmp_path / "empty.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(PipelineError):
        read_snapshot(tmp_path / "empty.jsonl")


def test_chunks_follow_the_knowledge_base_id_format() -> None:
    card = IdeaCard(id="card_1", name="Foo", summary="Invoices for freelancers", problem="Late payment", source="github",
                    url="https://example.org", text=" ".join(f"word{n}" for n in range(300)))
    chunks = chunk_card(card, window_words=120, overlap_words=20, max_windows=12)
    assert [evidence_id for evidence_id, _ in chunks] == ["card_1#c0", "card_1#c1", "card_1#c2", "card_1#c3"]
    assert chunks[0][1] == "Foo. Invoices for freelancers. Late payment."
    assert chunks[2][1].split()[0] == "word100"  # windows overlap by 20 words


@respx.mock
def test_cards_are_paged_from_a_running_knowledge_base(cards: list[IdeaCard]) -> None:
    pages = [cards[:3], cards[3:5]]

    def page(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        items = pages[0] if offset == 0 else pages[1] if offset == 3 else []
        return httpx.Response(200, json={"items": [card.model_dump(mode="json") for card in items], "total": 5})

    respx.get("http://kb.test/cards").mock(side_effect=page)
    with httpx.Client() as client:
        assert [card.id for card in fetch_cards("http://kb.test/", client, page_size=3)] == [card.id for card in cards[:5]]


@respx.mock
def test_evidence_can_come_from_the_knowledge_base_search() -> None:
    route = respx.post("http://kb.test/search").mock(return_value=httpx.Response(200, json={"items": [
        {"evidence_id": "card_9#c1", "card_id": "card_9", "quote": "Invoices are paid late.", "source": "github", "url": "https://example.org/9"},
    ]}))
    with httpx.Client() as client:
        items = kb_search("http://kb.test", client, "invoice reminders", 4, ("complaint",))
    assert [item.evidence_id for item in items] == ["card_9#c1"]
    sent = json.loads(route.calls.last.request.content)
    assert sent["top_k"] == 4 and sent["filters"]["kinds"] == ["complaint"]


def test_local_index_finds_the_matching_topic_first(index: LocalIndex) -> None:
    found = index.search("an invoice assistant that chases late invoices for freelancers", top_k=4)
    assert found and all("invoice" in item.quote.lower() for item in found[:2])
    assert max(sum(1 for item in found if item.card_id == card_id) for card_id in {i.card_id for i in found}) <= 2
    assert all(item.kind == "complaint" for item in index.search("invoice", top_k=5, kinds=("complaint",)))


# --------------------------------------------------------------------------- candidate ideas


def test_cards_from_excluded_sources_never_become_training_text(cards: list[IdeaCard], settings: dict[str, Any]) -> None:
    assert "card_yc1" in {card.id for card in cards}
    assert "card_yc1" not in {card.id for card in usable_cards(cards, settings)}
    for candidate in form_candidates(cards, settings, 13):
        assert "card_yc1" not in candidate.source_card_ids


def test_candidates_are_stable_and_each_card_starts_one_idea(cards: list[IdeaCard], settings: dict[str, Any]) -> None:
    first = list(form_candidates(cards, settings, 13))
    again = list(itertools.islice(form_candidates(cards, settings, 13), 10))
    assert [c.idea_id for c in again] == [c.idea_id for c in first[:10]]  # a longer run continues the same sequence
    assert len({c.idea_id for c in first}) == len(first)
    primaries = [c.source_card_ids[0] for c in first]
    assert len(set(primaries)) == len(primaries)
    assert {c.scenario for c in first} == set(settings["scenarios"])
    assert [c.idea_id for c in form_candidates(cards, settings, 14)][:10] != [c.idea_id for c in first[:10]]


def test_rows_show_their_evidence_ids_and_carry_only_rubric_features(rows: list[dict[str, Any]]) -> None:
    assert {row["dimension"] for row in rows} == set(DIMENSIONS)
    for row in rows:
        system, user = row["messages"]
        assert (system["role"], user["role"]) == ("system", "user")
        assert row["evidence_ids"] and all(f"[{evidence_id}]" in user["content"] for evidence_id in row["evidence_ids"])
        assert set(row["features"]) <= set(load_rubric(row["dimension"])["features"])
        assert row["features"], "every dimension gets at least one computed feature"
        assert row["row_id"] == f"{row['idea_id']}:{row['dimension']}"
        assert row["source_card_ids"] and row["rubric_version"].startswith(row["dimension"] + "@v")


def test_feasibility_features_are_consistent_with_the_profile(rows: list[dict[str, Any]]) -> None:
    row = next(row for row in rows if row["dimension"] == "feasibility")
    profile, features = row["profile"], row["features"]
    total = profile["hours_per_week"] * profile["weeks_available"] * profile["team_size"]
    assert features["total_hours"] == total
    assert features["hours_margin_ratio"] == pytest.approx((total - features["effort_hours"]) / total, abs=1e-3)


# --------------------------------------------------------------------------- drafting


def _candidates(cards: list[IdeaCard], settings: dict[str, Any], n: int = 12) -> list[Any]:
    return list(itertools.islice(form_candidates(cards, settings, 13), n))


def test_drafting_stops_at_the_cost_cap_and_resumes_without_paying_twice(
    tmp_path: Path, cards: list[IdeaCard], index: LocalIndex, settings: dict[str, Any], fake_hosted: Any
) -> None:
    drafts = tmp_path / "drafts.jsonl"
    client = fake_hosted(cost=0.001)
    reason = run_drafting(_candidates(cards, settings), index, settings, client, drafts, target=360, max_cost_usd=0.0055)
    assert "cost cap" in reason and client.calls == 5
    assert len(read_jsonl(drafts)) == 5

    second = fake_hosted(cost=0.001)
    reason = run_drafting(_candidates(cards, settings), index, settings, second, drafts, target=360, max_cost_usd=1.0, limit=7)
    assert "--limit 7" in reason and second.calls == 7
    row_ids = [row["row_id"] for row in read_jsonl(drafts)]
    assert len(row_ids) == 12 and len(set(row_ids)) == 12  # nothing was drafted twice


def test_a_draft_citing_an_unknown_id_is_kept_out_of_the_dataset(
    tmp_path: Path, cards: list[IdeaCard], index: LocalIndex, settings: dict[str, Any], fake_hosted: Any
) -> None:
    run_drafting(_candidates(cards, settings), index, settings, fake_hosted(bad_every=3), tmp_path / "drafts.jsonl", 360, 1.0, limit=30)
    drafts = read_jsonl(tmp_path / "drafts.jsonl")
    rejected = [row for row in drafts if not row["label"]]
    assert len(rejected) == 10 and all("not shown" in row["rejected"][0] for row in rejected)
    rows, report = assemble(tmp_path, target=360, seed=13)
    assert len(rows) == 20 and report["drafts_rejected"] == 10
    for row in rows:
        assert set(row["label"]["evidence_ids"]) <= set(row["evidence_ids"])
        assert row["checked"] is False and row["checked_by"] is None and "raw_reply" not in row


def test_drafting_stops_when_every_cell_is_full(
    tmp_path: Path, cards: list[IdeaCard], index: LocalIndex, settings: dict[str, Any], fake_hosted: Any
) -> None:
    client = fake_hosted()
    reason = run_drafting(_candidates(cards, settings, 40), index, settings, client, tmp_path / "drafts.jsonl", target=36, max_cost_usd=1.0)
    assert "full" in reason
    table = distribution(row for row in read_jsonl(tmp_path / "drafts.jsonl") if row["label"])
    assert empty_cells(table) == []


def test_assemble_keeps_hand_checked_rows_as_they_are(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    write_jsonl(tmp_path / "drafts.jsonl", rows)
    first, _ = assemble(tmp_path, target=36, seed=13)
    kept = next(row for row in rows if row["row_id"] not in {r["row_id"] for r in first})  # a row the balance left out
    kept.update(checked=True, checked_by="reviewer-a", label={**kept["label"], "score": 5, "reason": "Fixed by hand."})
    write_jsonl(tmp_path / "all.jsonl", [*first, kept])
    second, report = assemble(tmp_path, target=36, seed=13)
    survivor = next(row for row in second if row["row_id"] == kept["row_id"])
    assert survivor["checked_by"] == "reviewer-a" and survivor["label"]["reason"] == "Fixed by hand."
    assert report["checked_rows"] == 1


def test_balance_gives_every_dimension_the_same_share_and_fills_short_levels(rows: list[dict[str, Any]]) -> None:
    lopsided = [row for row in rows if not (row["dimension"] == "risk" and row["label"]["score"] in (0, 5))]
    picked = balance(lopsided, target=72, seed=13)
    table = distribution(picked)
    assert {dimension: sum(levels.values()) for dimension, levels in table.items()} == {d: 12 for d in DIMENSIONS}
    assert all(table["demand_pain"][str(level)] == 2 for level in LEVELS)
    assert table["risk"]["0"] == 0 and table["risk"]["5"] == 0 and sum(table["risk"].values()) == 12
    assert empty_cells(table) == ["risk=0", "risk=5"]
    assert [row["row_id"] for row in balance(lopsided, 72, 13)] == [row["row_id"] for row in picked]  # deterministic


def test_rerender_refreshes_stored_prompts(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    stale = [dict(row) for row in rows[:6]]
    stale[0]["messages"] = [{"role": "system", "content": "old prompt"}, stale[0]["messages"][1]]
    write_jsonl(tmp_path / "all.jsonl", stale)
    changed, lost = rerender(tmp_path)
    assert (changed, lost) == (1, 0)
    assert read_jsonl(tmp_path / "all.jsonl")[0]["messages"] == rows[0]["messages"]


def test_dry_run_calls_no_model_and_needs_no_key(tmp_path: Path, cards: list[IdeaCard], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    snapshot = tmp_path / "cards.jsonl"
    snapshot.write_text("\n".join(card.model_dump_json() for card in cards) + "\n", encoding="utf-8")
    assert main(["--snapshot", str(snapshot), "--data-dir", str(tmp_path / "data"), "--dry-run", "--target", "36"]) == 0
    assert "dry run:" in capsys.readouterr().out
    assert not (tmp_path / "data").exists()


def test_building_without_a_key_fails_before_any_call(tmp_path: Path, cards: list[IdeaCard], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    snapshot = tmp_path / "cards.jsonl"
    snapshot.write_text("\n".join(card.model_dump_json() for card in cards) + "\n", encoding="utf-8")
    assert main(["--snapshot", str(snapshot), "--data-dir", str(tmp_path / "data")]) == 2
    assert "OPENROUTER_API_KEY is not set" in capsys.readouterr().err


def test_pending_rows_skip_what_is_already_drafted(cards: list[IdeaCard], index: LocalIndex, settings: dict[str, Any]) -> None:
    candidates = _candidates(cards, settings, 3)
    everything = list(pending_rows(candidates, index, settings, {}))
    done = {everything[0]["row_id"]: {}}
    assert [row["row_id"] for row in pending_rows(candidates, index, settings, done)] == [row["row_id"] for row in everything[1:]]
