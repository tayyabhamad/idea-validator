"""make_corpus.py: paging through kb /cards and the deterministic selection. HTTP is mocked with respx."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from ivcommon import clients

HERE = Path(__file__).resolve().parent
KB = "http://kb.test"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("iv_retrieval_make_corpus", HERE / "make_corpus.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


make_corpus = _load()


def card(n: int) -> dict[str, Any]:
    return {"id": f"card_{n:08x}", "name": f"Card {n}", "source": "hn", "url": f"https://c{n}.test"}


def test_freezes_expected_cards_plus_a_stable_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(clients, "_shared", None)
    monkeypatch.setattr(make_corpus, "PAGE", 4)
    cards = [card(n) for n in range(10)]
    golden = tmp_path / "golden.jsonl"
    golden.write_text(json.dumps({"qid": "q1", "expected_card_ids": [cards[7]["id"], cards[9]["id"]]}) + "\n",
                      encoding="utf-8")

    def page(request: httpx.Request) -> httpx.Response:
        offset, limit = int(request.url.params["offset"]), int(request.url.params["limit"])
        return httpx.Response(200, json={"items": cards[offset : offset + limit], "total": len(cards)})

    outputs = []
    for name in ("a.jsonl", "b.jsonl"):
        with respx.mock as router:
            route = router.get(f"{KB}/cards").mock(side_effect=page)
            out = tmp_path / name
            assert make_corpus.main(["--kb-url", KB, "--out", str(out), "--golden", str(golden), "--size", "5"]) == 0
            assert route.call_count == 3  # 4 + 4 + 2 cards
        outputs.append(out.read_text(encoding="utf-8"))
    assert outputs[0] == outputs[1]  # the same kb gives the same corpus
    ids = [json.loads(line)["id"] for line in outputs[0].splitlines()]
    assert len(ids) == 5 and ids == sorted(ids) and {cards[7]["id"], cards[9]["id"]} <= set(ids)
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["expected_cards_missing_from_kb"] == []


def test_keeps_near_misses_and_reads_a_gzip_snapshot(tmp_path: Path) -> None:
    import gzip

    cards = [card(n) for n in range(30)]
    snapshot = tmp_path / "cards.jsonl.gz"
    with gzip.open(snapshot, "wt", encoding="utf-8") as file:
        file.write("".join(json.dumps(c) + "\n" for c in cards))
    golden = tmp_path / "golden.jsonl"
    golden.write_text(json.dumps({"qid": "q1", "expected_card_ids": [cards[3]["id"]],
                                  "near_miss_card_ids": [cards[20]["id"], cards[21]["id"]]}) + "\n", encoding="utf-8")
    out = tmp_path / "c.jsonl"
    assert make_corpus.main(["--snapshot", str(snapshot), "--out", str(out), "--golden", str(golden), "--size", "4"]) == 0
    ids = {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines()}
    assert len(ids) == 4 and {cards[3]["id"], cards[20]["id"], cards[21]["id"]} <= ids  # one random distractor


def test_reports_expected_cards_the_kb_does_not_have(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "_shared", None)
    golden = tmp_path / "golden.jsonl"
    golden.write_text(json.dumps({"qid": "q1", "expected_card_ids": ["card_gone"]}) + "\n", encoding="utf-8")
    with respx.mock as router:
        router.get(f"{KB}/cards").mock(return_value=httpx.Response(200, json={"items": [card(1)], "total": 1}))
        code = make_corpus.main(["--kb-url", KB, "--out", str(tmp_path / "c.jsonl"), "--golden", str(golden)])
    assert code == 1
