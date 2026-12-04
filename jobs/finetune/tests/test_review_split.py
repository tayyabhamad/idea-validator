"""The review sheet, reserving rows for the test set, and the split by idea."""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path
from typing import Any

import pytest
from iv_finetune.common import SELECTION_FILE, read_jsonl, read_selection, write_jsonl
from iv_finetune.labels import ANSWER_KEYS
from iv_finetune.review import COLUMNS, apply_sheet, read_sheet, reserve, select_for_review, write_csv, write_markdown
from iv_finetune.review import main as review_main
from iv_finetune.split import Labelled, chat_row, leak_check, load_labelled, split_rows
from iv_finetune.split import main as split_main


def ideas(rows: list[dict[str, Any]]) -> set[str]:
    return {row["idea_id"] for row in rows}


def entry(row: dict[str, Any], **cells: str) -> dict[str, str]:
    return {"row_id": row["row_id"], "corrected_score": "", "corrected_reason": "", "corrected_evidence_ids": "", "reviewer": "", **cells}


# --------------------------------------------------------------------------- review sheet


def test_review_selection_takes_whole_ideas(rows: list[dict[str, Any]]) -> None:
    chosen = select_for_review(rows, 36, 13)
    assert 36 <= len(chosen) < 42
    chosen_ids = {row["row_id"] for row in chosen}
    for row in rows:
        if row["idea_id"] in ideas(chosen):
            assert row["row_id"] in chosen_ids  # no row of a chosen idea is left behind
    cells = {(row["dimension"], row["label"]["score"]) for row in chosen}
    assert len(cells) >= 30  # spread over the 36 (dimension, score) cells


def test_sheet_opens_in_excel_and_reads_back(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    chosen = copy.deepcopy(rows[:6])
    chosen[0]["label"]["reason"] = "=SUM(1) looks like a formula"
    write_csv(tmp_path / "sheet.csv", chosen)
    write_markdown(tmp_path / "sheet.md", chosen)
    raw = (tmp_path / "sheet.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b'" =SUM(1)' in raw
    sheet = read_sheet(tmp_path / "sheet.csv")
    assert [line["row_id"] for line in sheet] == [row["row_id"] for row in chosen]
    assert set(sheet[0]) == set(COLUMNS)
    assert all(line["reviewer"] == "" and line["corrected_score"] == "" for line in sheet)
    for evidence_id in chosen[0]["evidence_ids"]:
        assert f"[{evidence_id}]" in sheet[0]["evidence"]
    assert "0:" in sheet[0]["rubric_anchors"] and "5:" in sheet[0]["rubric_anchors"]
    assert chosen[0]["row_id"] in (tmp_path / "sheet.md").read_text(encoding="utf-8")


def test_sheet_saved_with_semicolons_is_read(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    file = tmp_path / "sheet.csv"
    file.write_text(f"row_id;corrected_score;reviewer\n{rows[0]['row_id']};4;reviewer-a\n", encoding="cp1252")
    assert read_sheet(file) == [{"row_id": rows[0]["row_id"], "corrected_score": "4", "reviewer": "reviewer-a"}]


def test_import_refuses_a_row_without_a_reviewer(rows: list[dict[str, Any]]) -> None:
    before = copy.deepcopy(rows[0]["label"])
    result = apply_sheet(rows, [entry(rows[0], corrected_score="4"), entry(rows[1])])
    assert len(result.refused) == 1 and "reviewer column is empty" in result.refused[0]
    assert result.checked == 0 and result.not_reviewed == 1
    assert rows[0]["checked"] is False and rows[0]["checked_by"] is None and rows[0]["label"] == before
    assert rows[1]["checked"] is False


def test_import_marks_rows_checked_and_applies_corrections(rows: list[dict[str, Any]]) -> None:
    target = next(row for row in rows if len(row["evidence_ids"]) > 1)
    other = next(row for row in rows if row is not target)
    draft = copy.deepcopy(target["label"])
    new_score = (draft["score"] + 2) % 6
    result = apply_sheet(rows, [
        entry(other, reviewer="reviewer-a"),
        entry(target, reviewer="reviewer-b", corrected_score=str(new_score), corrected_reason="The second source says so.",
              corrected_evidence_ids=target["evidence_ids"][1]),
    ])
    assert (result.confirmed, result.corrected, result.refused) == (1, 1, [])
    assert other["checked"] is True and other["checked_by"] == "reviewer-a" and other["corrected"] is False
    assert target["checked"] is True and target["checked_by"] == "reviewer-b" and target["corrected"] is True
    assert target["label"] == {**draft, "score": new_score, "reason": "The second source says so.", "evidence_ids": [target["evidence_ids"][1]]}
    assert target["draft"] == draft


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ({"corrected_score": "7"}, "not a whole number from 0 to 5"),
        ({"corrected_score": "2.5"}, "not a whole number from 0 to 5"),
        ({"corrected_score": "good"}, "not a whole number from 0 to 5"),
        ({"corrected_evidence_ids": "card_zzz#c9"}, "corrected_evidence_ids"),
    ],
)
def test_import_refuses_bad_corrections(rows: list[dict[str, Any]], cells: dict[str, str], expected: str) -> None:
    result = apply_sheet(rows, [entry(rows[0], reviewer="reviewer-a", **cells)])
    assert result.checked == 0 and expected in result.refused[0]
    assert rows[0]["checked"] is False


def test_export_reserves_its_selection_and_import_refuses_without_reviewer(
    tmp_path: Path, rows: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "data", tmp_path / "review"
    write_jsonl(data / "all.jsonl", rows)
    assert review_main(["export", "--n", "24", "--out", str(out), "--data-dir", str(data)]) == 0
    selection = read_selection(data)
    stored = read_jsonl(data / "all.jsonl")
    marked = [row for row in stored if row.get("review_selected")]
    assert 24 <= len(marked) < 30
    assert selection["row_ids"] == [row["row_id"] for row in marked]
    assert selection["idea_ids"] == sorted(ideas(marked))
    assert [line["row_id"] for line in read_sheet(out / "review_sheet.csv")] == selection["row_ids"]

    # a second export keeps the reserved rows where they are, whatever --n says
    assert review_main(["export", "--n", "60", "--out", str(out), "--data-dir", str(data)]) == 0
    assert read_selection(data) == selection
    assert "unchanged" in capsys.readouterr().out

    sheet = read_sheet(out / "review_sheet.csv")
    sheet[0]["corrected_score"] = "1"  # a correction, but the reviewer cell stays empty
    with (out / "filled.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(sheet)
    assert review_main(["import", "--sheet", str(out / "filled.csv"), "--data-dir", str(data)]) == 1
    assert "REFUSED" in capsys.readouterr().out
    assert not any(row["checked"] for row in read_jsonl(data / "all.jsonl"))


def test_reselect_keeps_checked_rows_reserved(rows: list[dict[str, Any]]) -> None:
    first, new = reserve(rows, 12, 13, {})
    assert new and all(row["review_selected"] for row in first)
    apply_sheet(rows, [entry(first[0], reviewer="reviewer-a")])
    second, new = reserve(rows, 12, 99, {"row_ids": [row["row_id"] for row in first]}, reselect=True)
    assert new and first[0] not in second  # a checked row is not exported again
    assert first[0]["review_selected"] is True and first[0]["checked"] is True
    assert not any(row.get("review_selected") for row in rows if row not in second and not row["checked"])


# --------------------------------------------------------------------------- split


def test_split_never_puts_one_idea_in_two_sets(rows: list[dict[str, Any]]) -> None:
    chosen, _ = reserve(rows, 36, 13, {})
    apply_sheet(rows, [entry(row, reviewer="reviewer-a") for row in chosen[:12]])
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1)
    train, val, test = ideas(split.train), ideas(split.val), ideas(split.test)
    assert train and val and test
    assert not train & val and not train & test and not val & test
    assert len(split.train) + len(split.val) + len(split.test) + len(split.held_out) + len(split.excluded) == len(rows)
    check = leak_check(split, Labelled())
    assert check["passed"] and check["ideas_in_more_than_one_set"] == 0


def test_review_selected_but_unchecked_idea_lands_in_test_and_never_in_train_or_val(rows: list[dict[str, Any]]) -> None:
    chosen, _ = reserve(rows, 12, 13, {})
    assert not any(row["checked"] for row in rows)  # nobody has checked anything yet
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1)
    assert ideas(chosen) == ideas(split.test)
    assert not ideas(chosen) & (ideas(split.train) | ideas(split.val))
    assert {row["row_id"] for row in split.test} == {row["row_id"] for row in chosen}
    assert split.train and leak_check(split, Labelled())["passed"]


def test_selection_file_alone_reserves_the_ideas(rows: list[dict[str, Any]]) -> None:
    chosen, _ = reserve(copy.deepcopy(rows), 12, 13, {})
    selection = {"row_ids": [row["row_id"] for row in chosen], "idea_ids": sorted(ideas(chosen))}
    assert not any(row.get("review_selected") for row in rows)  # the marks were lost, the file was not
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1, selection=selection)
    assert ideas(split.test) == set(selection["idea_ids"])
    assert not set(selection["idea_ids"]) & (ideas(split.train) | ideas(split.val))
    assert leak_check(split, Labelled(), selection)["passed"]


def test_checked_rows_land_in_test_and_their_idea_leaves_training(rows: list[dict[str, Any]]) -> None:
    apply_sheet(rows, [entry(rows[0], reviewer="reviewer-a")])
    idea = rows[0]["idea_id"]
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1)
    assert [row["row_id"] for row in split.test] == [rows[0]["row_id"]]
    assert ideas(split.held_out) == {idea} and len(split.held_out) == sum(1 for row in rows if row["idea_id"] == idea) - 1
    assert idea not in ideas(split.train) | ideas(split.val)


def test_labelled_set_ideas_are_never_written(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    by_id, by_text = rows[0], next(row for row in rows if row["idea_id"] != rows[0]["idea_id"])
    file = tmp_path / "ideas.jsonl"
    file.write_text(
        json.dumps({"id": by_id["idea_id"], "text": "something else"}) + "\n"
        + json.dumps({"id": "lab_001", "text": "  " + by_text["idea_text"].upper().replace(" ", "   ") + "!!"}) + "\n",
        encoding="utf-8",
    )
    labelled = load_labelled([file, tmp_path / "missing.jsonl"])
    held = {by_id["idea_id"], by_text["idea_id"]}
    for row in rows:
        if row["idea_id"] in held:
            row["review_selected"] = True  # even a reserved row of a labelled-set idea is left out
    split = split_rows(rows, labelled, seed=13, val_fraction=0.1)
    assert not held & (ideas(split.train) | ideas(split.val) | ideas(split.test))
    assert ideas(split.excluded) == held
    assert leak_check(split, labelled)["labelled_set_ideas_in_any_set"] == 0


def test_the_same_idea_text_under_two_ids_stays_in_one_set(rows: list[dict[str, Any]]) -> None:
    twins = [{**copy.deepcopy(row), "idea_id": "ft_twin", "row_id": f"ft_twin:{row['dimension']}"}
             for row in rows if row["idea_id"] == rows[0]["idea_id"]]
    split = split_rows([*rows, *twins], Labelled(), seed=13, val_fraction=0.5)
    homes = [name for name, part in split.sets().items() if {"ft_twin", rows[0]["idea_id"]} & ideas(part)]
    assert len(homes) == 1
    assert leak_check(split, Labelled())["idea_texts_in_more_than_one_set"] == 0


def test_leak_check_fails_when_a_reserved_row_reaches_training(rows: list[dict[str, Any]]) -> None:
    reserve(rows, 12, 13, {})
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1)
    split.train.append(split.test[0])
    check = leak_check(split, Labelled())
    assert not check["passed"]
    assert check["reserved_rows_outside_test"] == 1 and check["ideas_in_more_than_one_set"] == 1


def test_chat_rows_have_three_messages_and_a_json_answer(rows: list[dict[str, Any]]) -> None:
    for row in rows[:12]:
        chat = chat_row(row)
        assert list(chat) == ["messages"]
        assert [message["role"] for message in chat["messages"]] == ["system", "user", "assistant"]
        answer = json.loads(chat["messages"][2]["content"])
        assert tuple(answer) == ANSWER_KEYS and answer["score"] == row["label"]["score"]
        assert set(answer["evidence_ids"]) <= set(row["evidence_ids"])
        assert all(f"[{evidence_id}]" in chat["messages"][1]["content"] for evidence_id in answer["evidence_ids"])


def test_split_command_writes_the_three_files(tmp_path: Path, rows: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "data"
    write_jsonl(data / "all.jsonl", rows)
    arguments = ["--data-dir", str(data), "--labelled", str(tmp_path / "none.jsonl")]

    assert split_main(arguments) == 1  # nothing reserved for hand-checking yet
    assert "reserved for hand-checking" in capsys.readouterr().err
    assert not (data / "train.jsonl").exists()

    assert review_main(["export", "--n", "60", "--out", str(tmp_path / "review"), "--data-dir", str(data)]) == 0
    assert split_main(arguments) == 0
    output = capsys.readouterr().out
    assert "=> PASS" in output and "0 checked so far" in output
    manifest = json.loads((data / "split.json").read_text(encoding="utf-8"))
    assert manifest["leak_check"]["passed"] and manifest["rows"]["test"] == read_selection(data)["row_ids"]
    assert (data / SELECTION_FILE).is_file()
    counts = {name: len(read_jsonl(data / f"{name}.jsonl")) for name in ("train", "val", "test")}
    assert counts == manifest["counts"] and counts["test"] >= 60 and counts["train"] > counts["val"] > 0
    for line in read_jsonl(data / "train.jsonl"):
        assert len(line["messages"]) == 3 and json.loads(line["messages"][2]["content"])["evidence_ids"]


def test_split_command_stops_on_an_outdated_prompt(tmp_path: Path, rows: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "data"
    reserve(rows, 60, 13, {})
    stale = next(row for row in rows if not row.get("review_selected"))
    stale["messages"] = [{"role": "system", "content": "an older prompt"}, stale["messages"][1]]
    write_jsonl(data / "all.jsonl", rows)
    arguments = ["--data-dir", str(data), "--labelled", str(tmp_path / "none.jsonl")]
    assert split_main(arguments) == 1
    assert "--rerender" in capsys.readouterr().err
    assert split_main([*arguments, "--allow-prompt-drift"]) == 0
