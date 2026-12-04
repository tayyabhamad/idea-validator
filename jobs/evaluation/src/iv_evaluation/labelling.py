"""Two-labeller sheets for the verdict labelled set.

    python -m iv_evaluation.labelling export --labellers L1 L2
    python -m iv_evaluation.labelling import --a sheets/labels_L1.csv --b sheets/labels_L2.csv [--resolved sheets/disagreements.csv]

`export` writes one CSV per labeller from `eval/labelled/candidates.jsonl`, the ideas in a
different order on each sheet and without the intended category, so neither the order nor the
category steers a verdict. `import` merges two filled sheets into `eval/labelled/ideas.jsonl`,
lists the ideas the labellers disagree on in `disagreements.csv`, and takes the verdict of a
disagreement from `--resolved` once the labellers have settled it together.

The procedure is in eval/labelled/README.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import CATEGORIES, EvalError, read_jsonl, root_dir
from .metrics import LABELS, normalise

SHEET_COLUMNS = ["id", "title", "text", "profile", "verdict", "notes", "labelled_by"]
DISAGREEMENT_COLUMNS = [
    "id", "title", "text", "profile", "verdict_a", "notes_a", "verdict_b", "notes_b", "resolved_verdict", "resolution_note",
]
_FORMULA_START = ("=", "+", "-", "@")


def labelled_dir() -> Path:
    return root_dir() / "eval" / "labelled"


def profile_line(profile: Mapping[str, Any]) -> str:
    per_week, weeks, team = (float(profile.get(key) or 0) for key in ("hours_per_week", "weeks_available", "team_size"))
    return (
        f"goal: {profile.get('goal')}; {per_week:g} h per week for {weeks:g} weeks, "
        f"team of {team:g} ({per_week * weeks * team:g} h in total); compute: {profile.get('compute')}; "
        f"skills: {', '.join(profile.get('skills') or [])}; interests: {', '.join(profile.get('interests') or [])}"
    )


def _cell(text: Any) -> str:
    value = str(text)
    return " " + value if value.startswith(_FORMULA_START) else value  # Excel must not read it as a formula


def write_csv(path: Path, columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), quoting=csv.QUOTE_ALL, lineterminator="\r\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path, required: Sequence[str]) -> list[dict[str, str]]:
    """Excel may have saved the sheet as UTF-8 or a Windows code page, with `,` or `;` between cells."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise EvalError(f"{path} cannot be read: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    header = text.splitlines()[0] if text else ""
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=max(",;\t", key=header.count))
    missing = set(required) - set(reader.fieldnames or [])
    if missing:
        raise EvalError(f"{path} is missing the column(s): {', '.join(sorted(missing))}")
    return [{key: (value or "").strip() for key, value in row.items() if key} for row in reader]


# --------------------------------------------------------------------------- export


def sheet_rows(candidates: Sequence[Mapping[str, Any]], labeller: str) -> list[dict[str, str]]:
    """The candidates in an order of this labeller's own (fixed by the labeller's id)."""
    ordered = sorted(candidates, key=lambda idea: hashlib.sha1(f"{labeller}|{idea['id']}".encode()).hexdigest())
    return [
        {"id": str(idea["id"]), "title": _cell(idea["title"]), "text": _cell(idea["text"]),
         "profile": profile_line(idea["profile"]), "verdict": "", "notes": "", "labelled_by": labeller}
        for idea in ordered
    ]


def load_candidates(path: Path) -> list[dict[str, Any]]:
    candidates = read_jsonl(path)
    if not candidates:
        raise EvalError(f"{path} is missing or empty")
    seen: set[str] = set()
    for idea in candidates:
        missing = [key for key in ("id", "title", "text", "profile") if not idea.get(key)]
        if missing:
            raise EvalError(f"{path}: candidate {idea.get('id', '?')} has no {', '.join(missing)}")
        if idea["id"] in seen:
            raise EvalError(f"{path}: the id {idea['id']} is used twice")
        if idea.get("category") not in CATEGORIES:
            raise EvalError(f"{path}: candidate {idea['id']} has the category {idea.get('category')!r}; use one of {', '.join(CATEGORIES)}")
        seen.add(idea["id"])
    return candidates


# --------------------------------------------------------------------------- import


@dataclass
class Merge:
    ideas: list[dict[str, Any]] = field(default_factory=list)  # lines of ideas.jsonl
    disagreements: list[dict[str, str]] = field(default_factory=list)  # every idea labelled differently
    unresolved: list[str] = field(default_factory=list)  # labelled differently and not settled yet
    incomplete: list[str] = field(default_factory=list)  # a label is missing or is not a verdict
    both: int = 0  # ideas both labellers gave a verdict
    same: int = 0  # of those, the ones with the same verdict
    kappa: float | None = None


def _labels(sheet: Sequence[Mapping[str, str]], what: str) -> dict[str, dict[str, str]]:
    by_id: dict[str, dict[str, str]] = {}
    for row in sheet:
        if not row.get("id"):
            continue
        if row["id"] in by_id:
            raise EvalError(f"{what}: the id {row['id']} appears twice")
        by_id[row["id"]] = dict(row)
    return by_id


def cohen_kappa(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Agreement between the two labellers beyond what their label frequencies give by chance."""
    if not pairs:
        return None
    observed = sum(1 for a, b in pairs if a == b) / len(pairs)
    count_a, count_b = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(count_a[label] * count_b[label] for label in LABELS) / len(pairs) ** 2
    return None if expected >= 1.0 else (observed - expected) / (1.0 - expected)


def merge(
    candidates: Sequence[Mapping[str, Any]], sheet_a: Sequence[Mapping[str, str]], sheet_b: Sequence[Mapping[str, str]],
    resolved: Sequence[Mapping[str, str]] = (), names: tuple[str, str] = ("A", "B"),
) -> Merge:
    """Two independent sheets become the labelled set. An idea is written only when both labellers
    gave a verdict and either they agree, or the disagreement has a resolved verdict."""
    labels_a, labels_b = _labels(sheet_a, "sheet A"), _labels(sheet_b, "sheet B")
    settled = _labels(resolved, "resolved sheet")
    result = Merge()
    pairs: list[tuple[str, str]] = []
    for idea in candidates:
        idea_id = str(idea["id"])
        row_a, row_b = labels_a.get(idea_id, {}), labels_b.get(idea_id, {})
        verdict_a, verdict_b = normalise(row_a.get("verdict")), normalise(row_b.get("verdict"))
        if verdict_a is None or verdict_b is None:
            result.incomplete.append(idea_id)
            continue
        pairs.append((verdict_a, verdict_b))
        labellers = [row_a.get("labelled_by") or names[0], row_b.get("labelled_by") or names[1]]
        final: str | None = verdict_a
        if verdict_a != verdict_b:
            earlier = settled.get(idea_id, {})
            final = normalise(earlier.get("resolved_verdict"))
            result.disagreements.append({
                "id": idea_id, "title": _cell(idea["title"]), "text": _cell(idea["text"]), "profile": profile_line(idea["profile"]),
                "verdict_a": verdict_a, "notes_a": row_a.get("notes", ""), "verdict_b": verdict_b, "notes_b": row_b.get("notes", ""),
                "resolved_verdict": final or "", "resolution_note": earlier.get("resolution_note", ""),
            })
            if final is None:
                result.unresolved.append(idea_id)
                continue
        result.ideas.append({
            "id": idea_id, "title": idea["title"], "text": idea["text"], "profile": idea["profile"],
            "human_verdict": final, "category": idea.get("category"), "labelled_by": labellers,
            "agreed": verdict_a == verdict_b,  # false: settled together after a first disagreement
        })
    result.both = len(pairs)
    result.same = sum(1 for a, b in pairs if a == b)
    result.kappa = cohen_kappa(pairs)
    return result


def write_ideas(path: Path, ideas: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(idea, ensure_ascii=False) + "\n" for idea in ideas), encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- command line


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_evaluation.labelling", description="Two-labeller sheets for the labelled set.")
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="write one empty sheet per labeller")
    export.add_argument("--labellers", nargs=2, default=["L1", "L2"], metavar="ID", help="two labeller ids (not names)")
    export.add_argument("--out", help="default: eval/labelled/sheets")
    load = commands.add_parser("import", help="merge two filled sheets into ideas.jsonl")
    load.add_argument("--a", required=True, help="the first labeller's filled sheet")
    load.add_argument("--b", required=True, help="the second labeller's filled sheet")
    load.add_argument("--resolved", help="disagreements.csv with `resolved_verdict` filled in")
    load.add_argument("--out", help="default: eval/labelled/ideas.jsonl")
    load.add_argument("--disagreements", help="default: disagreements.csv beside sheet A")
    for command in (export, load):
        command.add_argument("--candidates", help="default: eval/labelled/candidates.jsonl")
    args = parser.parse_args(argv)

    try:
        candidates = load_candidates(Path(args.candidates) if args.candidates else labelled_dir() / "candidates.jsonl")
        if args.command == "export":
            if args.labellers[0] == args.labellers[1]:
                raise EvalError("the two labeller ids must differ")
            out = Path(args.out) if args.out else labelled_dir() / "sheets"
            for labeller in args.labellers:
                write_csv(out / f"labels_{labeller}.csv", SHEET_COLUMNS, sheet_rows(candidates, labeller))
            print(f"{len(candidates)} ideas written to {out} for {' and '.join(args.labellers)}")
            print(f"fill the `verdict` column with one of: {', '.join(LABELS)}. Do not show your sheet to the other labeller.")
            return 0
        file_a, file_b = Path(args.a), Path(args.b)
        resolved = read_csv(Path(args.resolved), ["id", "resolved_verdict"]) if args.resolved else []
        result = merge(
            candidates, read_csv(file_a, ["id", "verdict"]), read_csv(file_b, ["id", "verdict"]), resolved,
            (file_a.stem.removeprefix("labels_"), file_b.stem.removeprefix("labels_")),
        )
        out = Path(args.out) if args.out else labelled_dir() / "ideas.jsonl"
        write_ideas(out, result.ideas)
        disagreements = Path(args.disagreements) if args.disagreements else file_a.parent / "disagreements.csv"
        if result.disagreements:
            write_csv(disagreements, DISAGREEMENT_COLUMNS, result.disagreements)
    except EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    share = f"{result.same / result.both:.1%}" if result.both else "n/a"
    kappa = "n/a" if result.kappa is None else f"{result.kappa:.2f}"
    print(f"{result.both} of {len(candidates)} ideas have two verdicts; the labellers agree on {result.same} ({share}), Cohen's kappa {kappa}")
    print(f"{len(result.ideas)} ideas written to {out}")
    for row in result.disagreements:
        state = f"resolved as {row['resolved_verdict']}" if row["resolved_verdict"] else "NOT RESOLVED"
        print(f"  disagreement {row['id']}: {row['verdict_a']} vs {row['verdict_b']} ({state})")
    if result.disagreements:
        print(f"disagreements listed in {disagreements}: discuss each, fill `resolved_verdict`, then import again with --resolved")
    if result.incomplete:
        print(f"no valid verdict from both labellers yet: {', '.join(result.incomplete)}")
    return 1 if result.unresolved or result.incomplete else 0


if __name__ == "__main__":
    raise SystemExit(main())
