"""Offline threshold tuning with the real Verdict Engine, and the two-labeller sheets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from iv_evaluation import labelling, tune
from iv_evaluation.config import CATEGORIES, root_dir
from iv_evaluation.metrics import LABELS
from iv_verdict.config import Rules, load_rules
from iv_verdict.engine import decide

from ivcommon.schemas import DIMENSIONS, VerdictRequest

from .conftest import PROFILE, make_request

# A small grid keeps the tests quick; the last tuning test runs the grid of config.yaml.
GRID = {"t_go": [65, 70, 75], "t_no": [45, 50], "floor": [1.5], "weight_presets": {"current": 0.0, "flatter": 0.5},
        "false_go_weight": 3.0, "margin": 1.0}


@pytest.fixture(scope="module")
def rules() -> Rules:
    return load_rules()


def results(rules: Rules, ideas: list[tuple[float, str]]) -> dict[str, Any]:
    """A results file: for each idea the request the engine got (six equal scores of `value`),
    the verdict the engine gives under the current rules, and the human verdict."""
    runs = []
    for number, (value, human) in enumerate(ideas, 1):
        request = make_request(value)
        recorded = decide(VerdictRequest.model_validate(request), rules).verdict
        runs.append({"id": f"lab_{number:03d}", "human_verdict": human, "system_verdict": recorded, "request": request})
    return {"runs": runs}


# 68 points is a PIVOT under T_go 70; the labellers called these four ideas GO.
CONTRIVED = [(3.4, "GO")] * 4 + [(4.2, "GO")] * 3 + [(3.0, "PIVOT")] * 3 + [(2.0, "NO-GO")] * 3


def test_current_rules_reproduce_the_recorded_verdicts(rules: Rules) -> None:
    document = results(rules, CONTRIVED)
    report = tune.tune(document, rules, GRID)
    assert report["reproduction"] == {"reproduced": 13, "of": 13, "mismatches": []}
    assert report["current"] == {"t_go": 70.0, "t_no": 50.0, "floor": 1.5, "weights": "current"}
    assert report["before"]["confusion"]["GO"] == {"GO": 3, "PIVOT": 4, "NO-GO": 0, "INSUFFICIENT_EVIDENCE": 0, "ERROR": 0}

    document["runs"][0]["system_verdict"] = "GO"  # a recorded verdict the current rules do not give
    mismatches = tune.tune(document, rules, GRID)["reproduction"]["mismatches"]
    assert mismatches == [{"id": "lab_001", "recorded": "GO", "recomputed": "PIVOT"}]


def test_tune_reports_a_better_setting_on_a_contrived_set(rules: Rules) -> None:
    report = tune.tune(results(rules, CONTRIVED), rules, GRID)
    assert report["changed"] is True
    assert report["chosen"] == {"t_go": 65.0, "t_no": 50.0, "floor": 1.5, "weights": "current"}  # one value moved, by one step
    assert report["before"]["agreement"] == pytest.approx(9 / 13) and report["after"]["agreement"] == 1.0
    assert report["before"]["false_go"]["count"] == 0 and report["after"]["false_go"]["count"] == 0
    assert report["after"]["confusion"]["GO"]["GO"] == 7 and report["after"]["cost"] == 0
    loo = report["leave_one_out"]
    assert loo["folds"] == 13 and loo["folds_choosing_the_same_setting"] == 13 and loo["held_out_agreement"] == 1.0
    assert report["verdict_yaml"] == "thresholds:\n  T_go: 65\n  T_no: 50\n  floor: 1.5"
    text = tune.format_report(report)
    assert "the current rules reproduce 13 of 13 recorded verdicts" in text and "values for config/verdict.yaml" in text
    assert "13 of 13 folds choose the same setting" in text


def test_the_current_rules_are_kept_when_only_one_idea_would_gain(rules: Rules) -> None:
    ideas = [(3.4, "GO")] + [(4.2, "GO")] * 3 + [(3.0, "PIVOT")] * 3 + [(2.0, "NO-GO")] * 3
    report = tune.tune(results(rules, ideas), rules, GRID)
    assert report["lowest_cost_setting"]["cost"] == 0 and report["lowest_cost_setting"]["t_go"] == 65.0
    assert report["changed"] is False and report["chosen"] == report["current"]  # within the margin: the simplest wins
    assert "no change recommended" in tune.format_report(report)


def test_leave_one_out_shows_a_choice_that_hangs_on_single_ideas(rules: Rules) -> None:
    ideas = [(3.4, "GO")] * 2 + [(4.2, "GO")] * 3 + [(3.0, "PIVOT")] * 3 + [(2.0, "NO-GO")] * 3
    report = tune.tune(results(rules, ideas), rules, GRID)
    assert report["changed"] is True and report["after"]["agreement"] == 1.0
    loo = report["leave_one_out"]
    # without either of the two ideas the change is not chosen, and that idea is then judged wrongly
    assert loo["folds_choosing_the_same_setting"] == 9 and loo["held_out_agreement"] == pytest.approx(9 / 11)
    assert loo["other_choices"] == [{"setting": report["current"], "left_out": ["lab_001", "lab_002"]}]


def test_a_false_go_costs_more_than_another_disagreement(rules: Rules) -> None:
    # T_go 65 turns one 68-point idea the labellers called PIVOT into a false GO, and fixes two missed GOs
    ideas = [(3.4, "GO")] * 2 + [(3.4, "PIVOT")] + [(4.2, "GO")] * 3 + [(2.0, "NO-GO")] * 3
    report = tune.tune(results(rules, ideas), rules, GRID)
    assert report["before"]["cost"] == 2 and report["changed"] is False  # 65 would cost 3: one false GO
    cheap = tune.tune(results(rules, ideas), rules, {**GRID, "false_go_weight": 1.0, "margin": 0.0})
    assert cheap["chosen"]["t_go"] == 65.0 and cheap["after"]["false_go"]["count"] == 1


def test_weight_presets_keep_every_row_at_100(rules: Rules) -> None:
    presets = tune.weight_presets(rules, {"current": 0.0, "flatter": 0.5, "sharper": -0.5})
    assert list(presets) == ["current", "flatter", "sharper"] and presets["current"] == rules.weights
    for name in ("flatter", "sharper"):
        for goal, row in presets[name].items():
            assert sum(row.values()) == pytest.approx(100.0, abs=1e-9) and min(row.values()) >= 0, (name, goal)
    startup = rules.weights["startup"]
    assert max(presets["flatter"]["startup"].values()) < max(startup.values()) < max(presets["sharper"]["startup"].values())
    assert sum(tune.blend(dict.fromkeys(DIMENSIONS, 100 / 6), 0.5).values()) == pytest.approx(100.0, abs=1e-9)
    changed = tune.rules_for(rules, tune.Setting(65, 45, 1.0, "flatter"), presets)
    assert (changed.t_go, changed.t_no, changed.floor) == (65, 45, 1.0) and changed.weights == presets["flatter"]
    assert rules.t_go == 70 and rules.weights["startup"] == startup  # the loaded rules are not modified


def test_ideas_without_recorded_scores_are_skipped_and_reported(rules: Rules) -> None:
    document = results(rules, CONTRIVED[:5])
    document["runs"].append({"id": "lab_099", "human_verdict": "GO", "system_verdict": "ERROR", "request": None})
    document["runs"].append({"id": "lab_100", "human_verdict": None, "system_verdict": "GO", "request": make_request(4.2)})
    cases, skipped = tune.load_cases(document)
    assert len(cases) == 5 and skipped == ["lab_099", "lab_100"]
    with pytest.raises(Exception, match="no idea with recorded scores"):
        tune.tune({"runs": document["runs"][-2:]}, rules, GRID)


def test_tune_command_uses_the_grid_of_the_config_and_edits_nothing(
    tmp_path: Path, rules: Rules, config: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    rules_file = root_dir() / "config" / "verdict.yaml"
    before = rules_file.read_bytes()
    (tmp_path / "results.json").write_text(json.dumps(results(rules, CONTRIVED)), encoding="utf-8")
    assert tune.main([str(tmp_path / "results.json"), "--out", str(tmp_path / "tune.json")]) == 0
    output = capsys.readouterr().out
    assert "T_go: 65" in output and "before: T_go 70" in output and "after: T_go 65" in output
    report = json.loads((tmp_path / "tune.json").read_text(encoding="utf-8"))
    grid = config["tune"]
    assert report["settings_tried"] == (len(grid["t_go"]) * len(grid["t_no"]) - 1) * len(grid["floor"]) * len(grid["weight_presets"])
    assert rules_file.read_bytes() == before  # the values are printed, the rules file is left alone
    assert tune.main([str(tmp_path / "missing.json")]) == 2


# --------------------------------------------------------------------------- labelling


def candidate(number: int, category: str = "borderline") -> dict[str, Any]:
    return {"id": f"lab_{number:03d}", "title": f"Idea {number}", "text": f"Text of idea {number} for students.", "profile": PROFILE,
            "human_verdict": None, "category": category, "labelled_by": None, "agreed": None}


def sheet(verdicts: dict[int, str], labeller: str) -> list[dict[str, str]]:
    return [{"id": f"lab_{number:03d}", "verdict": verdict, "notes": f"note {number}", "labelled_by": labeller} for number, verdict in verdicts.items()]


CANDIDATES = [candidate(1, "clear_go"), candidate(2), candidate(3, "clear_no_go"), candidate(4, "thin_evidence"), candidate(5)]


def test_the_shipped_candidates_are_unlabelled_and_cover_the_four_categories() -> None:
    candidates = labelling.load_candidates(root_dir() / "eval" / "labelled" / "candidates.jsonl")
    assert len(candidates) == 40 and len({idea["id"] for idea in candidates}) == 40
    assert {category: sum(1 for idea in candidates if idea["category"] == category) for category in CATEGORIES} == dict.fromkeys(CATEGORIES, 10)
    for idea in candidates:
        assert idea["human_verdict"] is None and idea["labelled_by"] is None and idea["agreed"] is None  # verdicts are for people to give
        assert 20 <= len(idea["text"]) <= 2000 and len(idea["title"]) <= 120  # what the gateway accepts
        assert set(idea["profile"]) == {"skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests"}
    assert len({json.dumps(idea["profile"], sort_keys=True) for idea in candidates}) == 8


def test_export_writes_one_sheet_per_labeller_without_the_category(tmp_path: Path) -> None:
    file = tmp_path / "candidates.jsonl"
    labelling.write_ideas(file, CANDIDATES)
    assert labelling.main(["export", "--candidates", str(file), "--out", str(tmp_path / "sheets"), "--labellers", "L1", "L2"]) == 0
    first = labelling.read_csv(tmp_path / "sheets" / "labels_L1.csv", ["id", "verdict"])
    second = labelling.read_csv(tmp_path / "sheets" / "labels_L2.csv", ["id", "verdict"])
    assert sorted(row["id"] for row in first) == sorted(row["id"] for row in second) == [idea["id"] for idea in CANDIDATES]
    assert [row["id"] for row in first] != [row["id"] for row in second]  # each labeller reads the ideas in another order
    assert list(first[0]) == labelling.SHEET_COLUMNS and "category" not in first[0]
    assert all(row["verdict"] == "" and row["labelled_by"] == "L1" for row in first)
    assert "360 h in total" in first[0]["profile"] and "clear_go" not in (tmp_path / "sheets" / "labels_L1.csv").read_text(encoding="utf-8-sig")
    assert labelling.main(["export", "--candidates", str(file), "--labellers", "L1", "L1"]) == 2


def test_merge_writes_agreed_ideas_and_lists_disagreements() -> None:
    a = sheet({1: "GO", 2: "pivot", 3: "No-Go", 4: "insufficient evidence", 5: ""}, "L1")
    b = sheet({1: "GO", 2: "NO-GO", 3: "NO-GO", 4: "INSUFFICIENT_EVIDENCE", 5: "GO"}, "L2")
    result = labelling.merge(CANDIDATES, a, b)
    assert [idea["id"] for idea in result.ideas] == ["lab_001", "lab_003", "lab_004"]
    assert result.ideas[0] == {"id": "lab_001", "title": "Idea 1", "text": "Text of idea 1 for students.", "profile": PROFILE,
                               "human_verdict": "GO", "category": "clear_go", "labelled_by": ["L1", "L2"], "agreed": True}
    assert all(idea["human_verdict"] in LABELS for idea in result.ideas)
    assert result.unresolved == ["lab_002"] and result.incomplete == ["lab_005"]
    assert (result.both, result.same) == (4, 3) and result.kappa == pytest.approx((0.75 - 0.25) / 0.75)
    row = result.disagreements[0]
    assert (row["id"], row["verdict_a"], row["verdict_b"], row["resolved_verdict"], row["notes_b"]) == ("lab_002", "PIVOT", "NO-GO", "", "note 2")


def test_a_resolved_disagreement_is_written_as_not_agreed() -> None:
    a, b = sheet({1: "GO", 2: "PIVOT"}, "L1"), sheet({1: "GO", 2: "NO-GO"}, "L2")
    resolved = [{"id": "lab_002", "resolved_verdict": "pivot", "resolution_note": "the duplicate is a different market"}]
    result = labelling.merge(CANDIDATES[:2], a, b, resolved)
    assert result.unresolved == [] and [idea["agreed"] for idea in result.ideas] == [True, False]
    assert result.ideas[1]["human_verdict"] == "PIVOT" and result.ideas[1]["labelled_by"] == ["L1", "L2"]
    assert result.disagreements[0]["resolved_verdict"] == "PIVOT"  # kept when the list is written again
    unresolved = labelling.merge(CANDIDATES[:2], a, b, [{"id": "lab_002", "resolved_verdict": "not sure"}])
    assert unresolved.unresolved == ["lab_002"]


def test_import_command_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file, sheets = tmp_path / "candidates.jsonl", tmp_path / "sheets"
    labelling.write_ideas(file, CANDIDATES[:3])
    labelling.main(["export", "--candidates", str(file), "--out", str(sheets)])
    for labeller, verdicts in (("L1", {"lab_001": "GO", "lab_002": "PIVOT", "lab_003": "NO-GO"}),
                               ("L2", {"lab_001": "GO", "lab_002": "GO", "lab_003": "NO-GO"})):
        rows = labelling.read_csv(sheets / f"labels_{labeller}.csv", ["id"])
        labelling.write_csv(sheets / f"labels_{labeller}.csv", labelling.SHEET_COLUMNS, [{**row, "verdict": verdicts[row["id"]]} for row in rows])
    arguments = ["import", "--a", str(sheets / "labels_L1.csv"), "--b", str(sheets / "labels_L2.csv"),
                 "--candidates", str(file), "--out", str(tmp_path / "ideas.jsonl")]
    assert labelling.main(arguments) == 1  # one disagreement is still open
    output = capsys.readouterr().out
    assert "agree on 2 (66.7%)" in output and "disagreement lab_002: PIVOT vs GO (NOT RESOLVED)" in output
    assert len((tmp_path / "ideas.jsonl").read_text(encoding="utf-8").splitlines()) == 2

    listed = labelling.read_csv(sheets / "disagreements.csv", ["id", "resolved_verdict"])
    labelling.write_csv(sheets / "disagreements.csv", labelling.DISAGREEMENT_COLUMNS, [{**listed[0], "resolved_verdict": "PIVOT"}])
    assert labelling.main([*arguments, "--resolved", str(sheets / "disagreements.csv")]) == 0
    ideas = [json.loads(line) for line in (tmp_path / "ideas.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(idea["id"], idea["human_verdict"], idea["agreed"]) for idea in ideas] == [
        ("lab_001", "GO", True), ("lab_002", "PIVOT", False), ("lab_003", "NO-GO", True)]
    assert set(ideas[0]) == {"id", "title", "text", "profile", "human_verdict", "category", "labelled_by", "agreed"}
