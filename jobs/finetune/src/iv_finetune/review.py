"""Hand-checking of draft labels.

    python -m iv_finetune.review export --n 72
    python -m iv_finetune.review import --sheet jobs/finetune/review/review_sheet.csv

`export` writes a CSV that opens in Excel and a Markdown copy that is easier to read. Whole
ideas are exported (all their rows), chosen so the sheet covers every dimension and score level
as evenly as the drafts allow.

`export` also reserves what it picked: the rows get `review_selected: true` in `data/all.jsonl`
and their row ids and idea ids are written to `data/review_selection.json`. `split` puts every
reserved idea in the test set, so training can run before anyone has checked a label and no
idea on the sheet can reach the training set. A second `export` writes the same selection again;
`--reselect` picks afresh (then split and train again).

Filling the sheet: write your reviewer id in `reviewer` on every row you checked. Leave the
`corrected_*` cells empty when the draft is right; otherwise write the right score (0 to 5),
reason, or evidence ids. `import` applies the corrections and marks the row `checked: true`.
A row with corrections but no reviewer is refused, and a row with neither is left unchecked.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common import (
    DATA_DIR,
    JOB_DIR,
    SELECTION_FILE,
    PipelineError,
    load_config,
    read_jsonl,
    read_selection,
    safe_output,
    stable_hash,
    write_json,
    write_jsonl,
)
from .labels import evidence_problems
from .prompt import MAX_QUOTE_CHARS, anchors, load_rubric

COLUMNS = [
    "row_id", "idea_id", "dimension", "idea", "profile", "features", "evidence", "rubric_anchors",
    "draft_score", "draft_confidence", "draft_evidence_ids", "draft_reason",
    "corrected_score", "corrected_reason", "corrected_evidence_ids", "reviewer",
]
_FORMULA_START = ("=", "+", "-", "@")
_ID_SPLIT = re.compile(r"[\s,;]+")


# --------------------------------------------------------------------------- export


def select_for_review(rows: Sequence[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    """Unchecked rows of whole ideas, picked one idea at a time: each time the idea whose rows
    fall in the (dimension, score) cells that are least covered so far."""
    counts: Counter[tuple[str, int]] = Counter(
        (row["dimension"], int(row["label"]["score"])) for row in rows if row.get("checked")
    )
    remaining: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not row.get("checked") and row.get("label"):
            remaining.setdefault(row["idea_id"], []).append(row)
    chosen: list[dict[str, Any]] = []

    def gain(idea_id: str) -> tuple[float, str]:
        value = sum(1.0 / (1 + counts[(row["dimension"], int(row["label"]["score"]))]) for row in remaining[idea_id])
        return round(value, 9), stable_hash(seed, idea_id)

    while remaining and len(chosen) < n:
        best = max(remaining, key=gain)
        for row in remaining.pop(best):
            chosen.append(row)
            counts[(row["dimension"], int(row["label"]["score"]))] += 1
    return chosen


def reserve(
    rows: list[dict[str, Any]], n: int, seed: int, recorded: Mapping[str, Any], reselect: bool = False
) -> tuple[list[dict[str, Any]], bool]:
    """The rows of the review sheet, marked `review_selected` in place. A recorded selection is
    used again, so the sheet and the reserved test ideas do not move between two exports;
    `reselect` drops the marks of rows nobody has checked and picks afresh.
    Returns (rows of the sheet, whether a new selection was made)."""
    recorded_ids = set(recorded.get("row_ids") or [])
    if recorded_ids and not reselect:
        chosen = [row for row in rows if row["row_id"] in recorded_ids and row.get("label")]
        new = False
    else:
        for row in rows:
            if not row.get("checked"):
                row.pop("review_selected", None)
        picked = {row["row_id"] for row in select_for_review(rows, n, seed)}
        chosen = [row for row in rows if row["row_id"] in picked]  # dataset order, the same on every export
        new = True
    for row in chosen:
        row["review_selected"] = True
    return chosen, new


def write_selection(data_dir: Path, rows: Sequence[Mapping[str, Any]], seed: int, requested: int) -> dict[str, Any]:
    """Record every reserved row of the dataset (selected for review, or already checked)."""
    reserved = [row for row in rows if row.get("review_selected") or row.get("checked")]
    selection = {
        "seed": seed,
        "requested_rows": requested,
        "row_ids": [row["row_id"] for row in reserved],
        "idea_ids": sorted({row["idea_id"] for row in reserved}),
    }
    write_json(data_dir / SELECTION_FILE, selection)
    return selection


def _cell(text: Any) -> str:
    """Text that Excel shows as text: a leading =, +, - or @ would be read as a formula."""
    value = str(text)
    return " " + value if value.startswith(_FORMULA_START) else value


def _evidence_lines(row: Mapping[str, Any]) -> list[str]:
    shown = set(row.get("evidence_ids") or [])
    lines = []
    for item in row.get("evidence") or []:
        if item.get("evidence_id") in shown:
            quote = " ".join(str(item.get("quote", "")).split())[:MAX_QUOTE_CHARS]
            lines.append(f"[{item['evidence_id']}] {quote}")
    return lines


def _profile_line(profile: Mapping[str, Any] | None) -> str:
    if not profile:
        return ""
    hours = float(profile.get("hours_per_week", 0)) * float(profile.get("weeks_available", 0)) * float(profile.get("team_size", 1))
    return (
        f"goal {profile.get('goal')}, {hours:g} hours in total, compute {profile.get('compute')}, "
        f"skills: {', '.join(profile.get('skills') or [])}; interests: {', '.join(profile.get('interests') or [])}"
    )


def sheet_row(row: Mapping[str, Any]) -> dict[str, str]:
    label = row["label"]
    rubric = anchors(load_rubric(row["dimension"]))
    return {
        "row_id": row["row_id"],
        "idea_id": row["idea_id"],
        "dimension": row["dimension"],
        "idea": _cell(row["idea_text"]),
        "profile": _profile_line(row.get("profile")),
        "features": json.dumps(row.get("features") or {}, ensure_ascii=False, sort_keys=True),
        "evidence": _cell("\n".join(_evidence_lines(row))),
        "rubric_anchors": "\n".join(f"{level}: {text}" for level, text in rubric.items()),
        "draft_score": str(label["score"]),
        "draft_confidence": str(label["confidence"]),
        "draft_evidence_ids": ", ".join(label["evidence_ids"]),
        "draft_reason": _cell(label["reason"]),
        "corrected_score": "",
        "corrected_reason": "",
        "corrected_evidence_ids": "",
        "reviewer": "",
    }


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    """UTF-8 with a byte-order mark and CRLF line ends, which Excel opens without an import step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(sheet_row(row))


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    lines = [
        "# Review sheet",
        "",
        f"{len(rows)} rows from {len({row['idea_id'] for row in rows})} ideas. Read here, type the corrections "
        "into `review_sheet.csv`: `corrected_score`, `corrected_reason`, `corrected_evidence_ids` (only when the "
        "draft is wrong) and `reviewer` (always, on every row you checked).",
        "",
    ]
    for number, row in enumerate(rows, 1):
        label = row["label"]
        rubric = load_rubric(row["dimension"])
        lines += [
            f"## {number}. `{row['row_id']}`",
            "",
            f"**Dimension:** {row['dimension']} (rubric {row.get('rubric_version', '')})",
            "",
            f"**Idea:** {row['idea_text']}",
            "",
            f"**Profile:** {_profile_line(row.get('profile'))}",
            "",
            f"**Features:** `{json.dumps(row.get('features') or {}, ensure_ascii=False, sort_keys=True)}`",
            "",
            "**Evidence shown to the model:**",
            "",
            *[f"- `{line.split('] ', 1)[0]}]` {line.split('] ', 1)[-1]}" for line in _evidence_lines(row)],
            "",
            "**Rubric anchors:**",
            "",
            *[f"- {level}: {text}" for level, text in anchors(rubric).items()],
            "",
            f"**Draft:** score **{label['score']}**, confidence {label['confidence']}, "
            f"cites {', '.join(f'`{evidence_id}`' for evidence_id in label['evidence_ids'])}",
            "",
            f"> {label['reason']}",
            "",
        ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- import


@dataclass
class ImportResult:
    confirmed: int = 0  # reviewer agreed with the draft
    corrected: int = 0  # reviewer changed something
    not_reviewed: int = 0
    refused: list[str] = field(default_factory=list)  # reasons, one per refused sheet row

    @property
    def checked(self) -> int:
        return self.confirmed + self.corrected


def read_sheet(path: Path) -> list[dict[str, str]]:
    """Read the filled sheet back. Excel may have saved it as UTF-8 or as a Windows code page,
    and with `;` as the separator in some regional settings."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    header = text.splitlines()[0] if text else ""
    delimiter = max(",;\t", key=header.count)
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    missing = {"row_id", "reviewer", "corrected_score"} - set(reader.fieldnames or [])
    if missing:
        raise PipelineError(f"{path} is missing the column(s): {', '.join(sorted(missing))}")
    return [{key: (value or "").strip() for key, value in row.items() if key} for row in reader]


def _score(text: str) -> int | None:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return None
    return int(value) if value == int(value) and 0 <= value <= 5 else None


def apply_sheet(rows: list[dict[str, Any]], sheet: Sequence[Mapping[str, str]]) -> ImportResult:
    """Apply a filled sheet to the dataset rows in place. A row is marked checked only when the
    reviewer column is filled; corrections without a reviewer are refused."""
    by_id = {row["row_id"]: row for row in rows}
    result = ImportResult()
    for entry in sheet:
        row_id = entry.get("row_id", "")
        reviewer = entry.get("reviewer", "")
        score_text = entry.get("corrected_score", "")
        reason = " ".join(entry.get("corrected_reason", "").split())
        ids_text = entry.get("corrected_evidence_ids", "")
        has_corrections = bool(score_text or reason or ids_text)
        if not row_id:
            continue
        if not reviewer:
            if has_corrections:
                result.refused.append(f"{row_id}: has corrections but the reviewer column is empty")
            else:
                result.not_reviewed += 1
            continue
        row = by_id.get(row_id)
        if row is None or not row.get("label"):
            result.refused.append(f"{row_id}: no such row in the dataset")
            continue
        label = dict(row["label"])
        if score_text:
            score = _score(score_text)
            if score is None:
                result.refused.append(f"{row_id}: corrected_score {score_text!r} is not a whole number from 0 to 5")
                continue
            label["score"] = score
        if ids_text:
            cited = [part for part in _ID_SPLIT.split(ids_text) if part]
            problems = evidence_problems(cited, row.get("evidence_ids") or [])
            if problems:
                result.refused.append(f"{row_id}: corrected_evidence_ids: {problems[0]}")
                continue
            label["evidence_ids"] = list(dict.fromkeys(cited))
        if reason:
            label["reason"] = reason
        row.setdefault("draft", dict(row["label"]))
        changed = label != row["draft"]
        row["label"] = label
        row["checked"] = True
        row["checked_by"] = reviewer
        row["corrected"] = changed
        if changed:
            result.corrected += 1
        else:
            result.confirmed += 1
    return result


# --------------------------------------------------------------------------- command line


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.review", description="Export and import the hand-check sheet.")
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="write review_sheet.csv and review_sheet.md")
    export.add_argument("--n", type=int, help="rows to export (whole ideas; default: review.rows in config.yaml)")
    export.add_argument("--out", default=str(JOB_DIR / "review"))
    export.add_argument("--seed", type=int, help="default: review.seed in config.yaml")
    export.add_argument("--reselect", action="store_true", help="discard the recorded selection and pick afresh")
    load = commands.add_parser("import", help="apply a filled sheet to data/all.jsonl")
    load.add_argument("--sheet", required=True)
    for command in (export, load):
        command.add_argument("--data-dir", default=str(DATA_DIR))
    args = parser.parse_args(argv)
    safe_output()

    try:
        dataset = Path(args.data_dir) / "all.jsonl"
        rows = read_jsonl(dataset)
        if not rows:
            raise PipelineError(f"{dataset} is missing or empty: run build_dataset first")
        if args.command == "export":
            settings = load_config()["review"]
            wanted = args.n or int(settings["rows"])
            seed = args.seed if args.seed is not None else int(settings.get("seed", 13))
            data_dir = Path(args.data_dir)
            recorded = read_selection(data_dir)
            chosen, new = reserve(rows, wanted, seed, recorded, args.reselect)
            if not chosen:
                raise PipelineError("no row to review: the recorded selection matches no row of the dataset (pass --reselect), or every row is checked")
            if not new:  # the recorded selection stands, with the settings that made it
                seed, wanted = int(recorded.get("seed", seed)), int(recorded.get("requested_rows", wanted))
            write_jsonl(dataset, rows)
            selection = write_selection(data_dir, rows, seed, wanted)
            out = Path(args.out)
            write_csv(out / "review_sheet.csv", chosen)
            write_markdown(out / "review_sheet.md", chosen)
            cells = Counter((row["dimension"], int(row["label"]["score"])) for row in chosen)
            print(f"{len(chosen)} rows from {len({row['idea_id'] for row in chosen})} ideas written to {out}")
            print(f"covers {len(cells)} of 36 (dimension, score) cells; already checked: {sum(1 for r in rows if r.get('checked'))}")
            print(
                f"reserved for the test set: {len(selection['row_ids'])} rows of {len(selection['idea_ids'])} ideas "
                f"({'new selection' if new else 'the recorded selection, unchanged'}), recorded in {data_dir / SELECTION_FILE}"
            )
            if new and args.reselect:
                print("WARNING: a model trained before this reselection may have seen the newly reserved ideas: run split and train again")
            return 0
        result = apply_sheet(rows, read_sheet(Path(args.sheet)))
        if result.checked:
            write_jsonl(dataset, rows)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    total = sum(1 for row in rows if row.get("checked"))
    print(f"checked from this sheet: {result.checked} ({result.confirmed} confirmed, {result.corrected} corrected); "
          f"not reviewed: {result.not_reviewed}; checked rows in the dataset now: {total}")
    for reason in result.refused:
        print(f"REFUSED {reason}")
    return 1 if result.refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
