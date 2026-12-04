"""Split the dataset by idea, never by row.

    python -m iv_finetune.split

Rules:
  * every row of one idea goes to the same set (ideas with the same text count as one idea);
  * the test set is the rows reserved for hand-checking: every idea with a row that
    `review export` selected (`review_selected`, `data/review_selection.json`) or that is already
    `checked` is a test idea, whether or not anyone has checked it yet. Training can therefore
    run before the checking is done. Rows of a test idea that are not reserved are held out of
    all three files;
  * an idea of the verdict-tuning labelled set (`eval/labelled/ideas.jsonl`, and the candidates
    waiting to be labelled) is never written to any file;
  * the remaining ideas are divided into train and validation.

Output: `data/train.jsonl`, `data/val.jsonl`, `data/test.jsonl`, each line
`{"messages": [system, user, assistant]}`, and `data/split.json` with the row ids per file and
the leak check. The leak check is computed from the finished sets, not from the way they were made.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common import (
    DATA_DIR,
    PipelineError,
    load_config,
    norm_text,
    read_jsonl,
    read_selection,
    repo_root,
    safe_output,
    stable_hash,
    write_json,
    write_jsonl,
)
from .labels import canonical_answer
from .prompt import PROMPT_VERSION, render_row

SETS = ("train", "val", "test")


@dataclass
class Labelled:
    """Ideas that belong to the verdict-tuning set."""

    ids: set[str] = field(default_factory=set)
    texts: set[str] = field(default_factory=set)

    def holds(self, row: Mapping[str, Any]) -> bool:
        return row["idea_id"] in self.ids or norm_text(row["idea_text"]) in self.texts


def load_labelled(paths: Iterable[str | Path]) -> Labelled:
    labelled = Labelled()
    for path in paths:
        for idea in read_jsonl(path):
            if idea.get("id"):
                labelled.ids.add(str(idea["id"]))
            if idea.get("text"):
                labelled.texts.add(norm_text(str(idea["text"])))
    return labelled


@dataclass
class Split:
    train: list[dict[str, Any]] = field(default_factory=list)
    val: list[dict[str, Any]] = field(default_factory=list)
    test: list[dict[str, Any]] = field(default_factory=list)
    held_out: list[dict[str, Any]] = field(default_factory=list)  # rows of test ideas that are not reserved
    excluded: list[dict[str, Any]] = field(default_factory=list)  # rows of labelled-set ideas

    def sets(self) -> dict[str, list[dict[str, Any]]]:
        return {"train": self.train, "val": self.val, "test": self.test}


def _unit(row: Mapping[str, Any]) -> str:
    """What must stay together: the idea, identified by its text."""
    return norm_text(row["idea_text"])


def _ids(selection: Mapping[str, Any] | None, key: str) -> set[str]:
    return {str(value) for value in (selection or {}).get(key) or []}


def is_reserved(row: Mapping[str, Any], selection: Mapping[str, Any] | None = None) -> bool:
    """Set aside for hand-checking: selected for review, already checked, or listed in the selection file."""
    return bool(row.get("checked") or row.get("review_selected") or row["row_id"] in _ids(selection, "row_ids"))


def split_rows(
    rows: Sequence[dict[str, Any]], labelled: Labelled, seed: int, val_fraction: float, selection: Mapping[str, Any] | None = None
) -> Split:
    usable = [row for row in rows if row.get("label") and not row.get("stale")]
    result = Split(excluded=[row for row in usable if labelled.holds(row)])
    kept = [row for row in usable if not labelled.holds(row)]
    reserved_ideas = _ids(selection, "idea_ids")
    test_units = {_unit(row) for row in kept if is_reserved(row, selection) or row["idea_id"] in reserved_ideas}
    others = sorted({_unit(row) for row in kept} - test_units, key=lambda unit: stable_hash(seed, unit))
    n_val = max(1, round(len(others) * val_fraction)) if len(others) >= 2 and val_fraction > 0 else 0
    val_units = set(others[:n_val])
    for row in kept:
        unit = _unit(row)
        if unit in test_units:
            (result.test if is_reserved(row, selection) else result.held_out).append(row)
        elif unit in val_units:
            result.val.append(row)
        else:
            result.train.append(row)
    return result


def chat_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """The chat format the trainer reads: system, user, and the label as the assistant's JSON answer."""
    system, user = row["messages"]
    return {
        "messages": [
            {"role": "system", "content": system["content"]},
            {"role": "user", "content": user["content"]},
            {"role": "assistant", "content": canonical_answer(row["label"])},
        ]
    }


def leak_check(split: Split, labelled: Labelled, selection: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Counts that must all be zero."""
    sets = split.sets()
    reserved_ideas = _ids(selection, "idea_ids")
    everything = [*split.train, *split.val, *split.test, *split.held_out]
    reserved_units = {_unit(row) for row in everything if is_reserved(row, selection) or row["idea_id"] in reserved_ideas}
    ideas = {name: {row["idea_id"] for row in rows} for name, rows in sets.items()}
    texts = {name: {_unit(row) for row in rows} for name, rows in sets.items()}
    pairs = [("train", "val"), ("train", "test"), ("val", "test")]
    written = [row for rows in sets.values() for row in rows]
    check = {
        "ideas_in_more_than_one_set": sum(len(ideas[a] & ideas[b]) for a, b in pairs),
        "idea_texts_in_more_than_one_set": sum(len(texts[a] & texts[b]) for a, b in pairs),
        "labelled_set_ideas_in_any_set": len({row["idea_id"] for row in written if labelled.holds(row)}),
        "reserved_rows_outside_test": sum(1 for name in ("train", "val") for row in sets[name] if is_reserved(row, selection)),
        "reserved_ideas_outside_test": len(reserved_units & (texts["train"] | texts["val"])),
        "unreserved_rows_in_test": sum(1 for row in sets["test"] if not is_reserved(row, selection)),
    }
    check["passed"] = not any(check.values())
    return check


def prompt_drift(rows: Iterable[Mapping[str, Any]]) -> int:
    """Rows whose stored prompt differs from what the scorer would build today."""
    return sum(1 for row in rows if render_row(row) != row.get("messages"))


def write_split(split: Split, data_dir: Path, seed: int, check: Mapping[str, Any]) -> dict[str, Any]:
    for name, rows in split.sets().items():
        write_jsonl(data_dir / f"{name}.jsonl", (chat_row(row) for row in rows))
    all_ideas = {row["idea_id"] for rows in split.sets().values() for row in rows}
    manifest = {
        "seed": seed,
        "prompt_version": PROMPT_VERSION,
        "counts": {name: len(rows) for name, rows in split.sets().items()},
        "ideas": {name: len({row["idea_id"] for row in rows}) for name, rows in split.sets().items()},
        "test_share_of_ideas": round(len({row["idea_id"] for row in split.test}) / len(all_ideas), 4) if all_ideas else 0.0,
        "test_rows_checked": sum(1 for row in split.test if row.get("checked")),
        "held_out_rows": [row["row_id"] for row in split.held_out],
        "excluded_rows": [row["row_id"] for row in split.excluded],
        "leak_check": dict(check),
        "rows": {name: [row["row_id"] for row in rows] for name, rows in split.sets().items()},
    }
    write_json(data_dir / "split.json", manifest)
    return manifest


def report(split: Split, manifest: Mapping[str, Any], target_share: float) -> str:
    lines = [f"split by idea (seed {manifest['seed']})", f"  {'set':<10}{'rows':>6}{'ideas':>7}"]
    notes = {"test": f"reserved for hand-checking; {manifest['test_rows_checked']} checked so far"}
    for name in SETS:
        lines.append(f"  {name:<10}{manifest['counts'][name]:>6}{manifest['ideas'][name]:>7}  {notes.get(name, '')}".rstrip())
    lines.append(f"  {'held out':<10}{len(split.held_out):>6}{'':>7}  rows of test ideas that are not reserved")
    lines.append(f"  {'excluded':<10}{len(split.excluded):>6}{len({r['idea_id'] for r in split.excluded}):>7}  ideas of the verdict-tuning labelled set")
    lines.append(f"test share of ideas: {manifest['test_share_of_ideas']:.1%} (target about {target_share:.0%})")
    lines.append("leak check")
    check = manifest["leak_check"]
    for key, value in check.items():
        if key != "passed":
            lines.append(f"  {key.replace('_', ' ')}: {value}")
    lines.append("  => PASS" if check["passed"] else "  => FAIL")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    root = repo_root()
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.split", description="Split data/all.jsonl by idea.")
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument(
        "--labelled", action="append",
        help="labelled-set file whose ideas are excluded (repeatable; default: eval/labelled/ideas.jsonl and candidates.jsonl)",
    )
    parser.add_argument("--seed", type=int)
    parser.add_argument("--val-fraction", type=float)
    parser.add_argument("--min-test-rows", type=int, help="fail when fewer rows are reserved for hand-checking (course minimum 60)")
    parser.add_argument("--allow-prompt-drift", action="store_true", help="write the files even if stored prompts are out of date")
    args = parser.parse_args(argv)
    safe_output()

    try:
        settings = load_config()["split"]
        data_dir = Path(args.data_dir)
        rows = read_jsonl(data_dir / "all.jsonl")
        if not rows:
            raise PipelineError(f"{data_dir / 'all.jsonl'} is missing or empty: run build_dataset first")
        labelled_paths = args.labelled or [root / "eval" / "labelled" / "ideas.jsonl", root / "eval" / "labelled" / "candidates.jsonl"]
        labelled = load_labelled(labelled_paths)
        seed = args.seed if args.seed is not None else int(settings["seed"])
        val_fraction = args.val_fraction if args.val_fraction is not None else float(settings["val_fraction"])
        selection = read_selection(data_dir)
        split = split_rows(rows, labelled, seed, val_fraction, selection)
        check = leak_check(split, labelled, selection)
        min_test_rows = args.min_test_rows if args.min_test_rows is not None else int(settings["min_test_rows"])
        problems = []
        if not check["passed"]:
            problems.append("the leak check failed")
        if not split.train:
            problems.append("no training rows are left")
        if len(split.test) < min_test_rows:
            problems.append(
                f"only {len(split.test)} row(s) are reserved for hand-checking; the course needs {min_test_rows}. Run "
                "`python -m iv_finetune.review export` first (or pass --min-test-rows 0 for a trial run)"
            )
        drift = prompt_drift(row for rows_ in split.sets().values() for row in rows_)
        if drift and not args.allow_prompt_drift:
            problems.append(
                f"{drift} row(s) were rendered with an older scorer prompt or rubric. "
                "Run `python -m iv_finetune.build_dataset --rerender` first"
            )
        if problems:
            for problem in problems:
                print(f"error: {problem}", file=sys.stderr)
            return 1
        manifest = write_split(split, data_dir, seed, check)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(report(split, manifest, float(settings.get("test_fraction", 0.2))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
