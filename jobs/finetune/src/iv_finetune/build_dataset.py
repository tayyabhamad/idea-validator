"""Build the labelled dataset: `data/all.jsonl`.

    python -m iv_finetune.build_dataset --snapshot path/to/cards.jsonl.gz
    python -m iv_finetune.build_dataset --kb-url http://<kb host>:<port>

Cards are read from a knowledge-base snapshot or from a running knowledge base. Candidate ideas
are formed from them, each (idea, dimension) pair gets evidence and features, the prompt is built
by the scorer's own `build_messages`, and the hosted model (tier `bulk` in `config/models.yaml`)
drafts the label. A draft enters the dataset only if it passes `labels.validate_draft`.

Every draft, accepted or rejected, is appended to `data/drafts.jsonl`, so the command can be
stopped and started again without paying twice. `data/all.jsonl` is then a balanced selection of
the accepted drafts. Rows that a person has already checked are always kept as they are.

This job runs outside the cluster and calls OpenRouter directly (OPENROUTER_API_KEY).
"""

from __future__ import annotations

import argparse
import itertools
import math
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx

from ivcommon.schemas import EvidenceItem

from .candidates import Candidate, Search, evidence_for, features_for, form_candidates
from .cards import LocalIndex, fetch_cards, kb_search, read_snapshot
from .common import (
    DATA_DIR,
    DIMENSIONS,
    LEVELS,
    PipelineError,
    append_jsonl,
    load_config,
    read_jsonl,
    safe_output,
    stable_hash,
    write_json,
    write_jsonl,
)
from .hosted import ChatClient, HostedError, Tier, load_tier
from .labels import answer_schema, validate_draft
from .prompt import PROMPT_VERSION, build_messages, load_rubric, render_row, rubric_version, shown_evidence_ids

COURSE_MIN_ROWS = 300
MAX_CONSECUTIVE_ERRORS = 5


# --------------------------------------------------------------------------- rows


def make_row(
    candidate: Candidate,
    dimension: str,
    mode: str,
    evidence: Sequence[EvidenceItem],
    features: Mapping[str, Any],
    rubric: Mapping[str, Any],
) -> dict[str, Any]:
    """One unlabelled example: the inputs, the rendered prompt and the ids the prompt shows."""
    items = [item.model_dump(mode="json", exclude_none=True) for item in evidence]
    messages = build_messages(dimension, rubric, candidate.text, items, features, candidate.profile)
    return {
        "row_id": f"{candidate.idea_id}:{dimension}",
        "idea_id": candidate.idea_id,
        "dimension": dimension,
        "idea_title": candidate.title,
        "idea_text": candidate.text,
        "scenario": candidate.scenario,
        "evidence_mode": mode,
        "source_card_ids": list(candidate.source_card_ids),
        "evidence": items,
        "evidence_ids": shown_evidence_ids(items, messages),
        "features": dict(features),
        "profile": dict(candidate.profile),
        "rubric_version": rubric_version(rubric),
        "prompt_version": PROMPT_VERSION,
        "messages": messages,
    }


def draft_label(row: dict[str, Any], client: ChatClient, settings: Mapping[str, Any]) -> dict[str, Any]:
    """Ask the hosted model for a label and validate it. The reply is kept when it is rejected."""
    reply = client.chat(
        row["messages"],
        schema=answer_schema(integer_score=True),
        temperature=float(settings.get("label_temperature", 0.2)),
        max_tokens=int(settings.get("label_max_tokens", 220)),
    )
    label, problems = validate_draft(reply.content, row["evidence_ids"])
    return {
        **row,
        "label": label,
        "draft": label,
        "rejected": problems,
        "raw_reply": None if label else reply.content[:1000],
        "draft_model": reply.model,
        "cost_usd": reply.cost_usd,
        "checked": False,
        "checked_by": None,
    }


# --------------------------------------------------------------------------- balance and report


def distribution(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    """Rows per dimension and score level."""
    table = {dimension: {str(level): 0 for level in LEVELS} for dimension in DIMENSIONS}
    for row in rows:
        table[row["dimension"]][str(int(row["label"]["score"]))] += 1
    return table


def empty_cells(table: Mapping[str, Mapping[str, int]]) -> list[str]:
    return [f"{dimension}={level}" for dimension, levels in table.items() for level, count in levels.items() if count == 0]


def format_distribution(table: Mapping[str, Mapping[str, int]]) -> str:
    lines = [f"{'dimension':<16}" + "".join(f"{level:>5}" for level in LEVELS) + f"{'total':>7}"]
    for dimension, levels in table.items():
        counts = [levels[str(level)] for level in LEVELS]
        lines.append(f"{dimension:<16}" + "".join(f"{count:>5}" for count in counts) + f"{sum(counts):>7}")
    totals = [sum(table[dimension][str(level)] for dimension in table) for level in LEVELS]
    lines.append(f"{'all':<16}" + "".join(f"{count:>5}" for count in totals) + f"{sum(totals):>7}")
    return "\n".join(lines)


def balance(rows: Sequence[dict[str, Any]], target: int, seed: int, keep_ids: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Pick about `target` rows, the same number per dimension and, as far as the drafts allow,
    per score level. A level that is short is made up from the levels of the same dimension that
    have the fewest rows so far. Rows in `keep_ids` (hand-checked) are always picked."""
    per_dimension = math.ceil(target / len(DIMENSIONS))
    per_cell = math.ceil(per_dimension / len(LEVELS))
    selected: list[dict[str, Any]] = []
    for dimension in DIMENSIONS:
        cells: dict[int, list[dict[str, Any]]] = {level: [] for level in LEVELS}
        for row in rows:
            if row["dimension"] == dimension:
                cells[int(row["label"]["score"])].append(row)
        take: dict[int, int] = {}
        for level, cell in cells.items():
            cell.sort(key=lambda row: (row["row_id"] not in keep_ids, stable_hash(seed, row["row_id"])))
            kept = sum(1 for row in cell if row["row_id"] in keep_ids)
            take[level] = max(kept, min(per_cell, len(cell)))
        while sum(take.values()) < per_dimension:
            open_levels = [level for level in LEVELS if take[level] < len(cells[level])]
            if not open_levels:
                break
            take[min(open_levels, key=lambda level: (take[level], level))] += 1
        for level in LEVELS:
            selected += cells[level][: take[level]]
    return sorted(selected, key=lambda row: (row["idea_id"], DIMENSIONS.index(row["dimension"])))


def assemble(data_dir: Path, target: int, seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Write `all.jsonl` from the accepted drafts, keeping every row that a person already
    checked or that `review export` reserved for checking."""
    drafts = read_jsonl(data_dir / "drafts.jsonl")
    accepted = {row["row_id"]: row for row in drafts if row.get("label") and not row.get("stale")}
    checked = {
        row["row_id"]: row for row in read_jsonl(data_dir / "all.jsonl") if row.get("checked") or row.get("review_selected")
    }
    pool = {**accepted, **checked}
    rows = balance(list(pool.values()), target, seed, frozenset(checked))
    for row in rows:
        row.pop("raw_reply", None)
        row.pop("rejected", None)
    write_jsonl(data_dir / "all.jsonl", rows)
    table = distribution(rows)
    report = {
        "total": len(rows),
        "target": target,
        "ideas": len({row["idea_id"] for row in rows}),
        "by_dimension": table,
        "empty_cells": empty_cells(table),
        "checked_rows": sum(1 for row in rows if row.get("checked")),
        "review_selected_rows": sum(1 for row in rows if row.get("review_selected")),
        "drafts": len(drafts),
        "drafts_accepted": len(accepted),
        "drafts_rejected": sum(1 for row in drafts if not row.get("label")),
        "drafts_cost_usd": round(sum(float(row.get("cost_usd") or 0) for row in drafts), 6),
        "label_models": sorted({str(row.get("draft_model")) for row in rows if row.get("draft_model")}),
        "prompt_version": PROMPT_VERSION,
        "meets_course_minimum": len(rows) >= COURSE_MIN_ROWS,
    }
    write_json(data_dir / "distribution.json", report)
    return rows, report


# --------------------------------------------------------------------------- drafting


def pending_rows(
    candidates: Iterable[Candidate],
    index: LocalIndex,
    settings: Mapping[str, Any],
    done: Mapping[str, Any],
    skip_dimension: Any = lambda dimension: False,
    search: Search | None = None,
) -> Iterable[dict[str, Any]]:
    """Unlabelled rows in the order they will be drafted: idea by idea, the six dimensions in turn."""
    rubrics = {dimension: load_rubric(dimension) for dimension in DIMENSIONS}
    for candidate in candidates:
        for dimension in DIMENSIONS:
            if f"{candidate.idea_id}:{dimension}" in done or skip_dimension(dimension):
                continue
            mode, evidence = evidence_for(candidate, dimension, index, settings, search)
            if not evidence:
                continue
            features = features_for(dimension, rubrics[dimension], candidate, evidence, index, settings)
            row = make_row(candidate, dimension, mode, evidence, features, rubrics[dimension])
            if row["evidence_ids"]:  # nothing to cite means nothing to label
                yield row


def run_drafting(
    candidates: Iterable[Candidate],
    index: LocalIndex,
    settings: Mapping[str, Any],
    client: ChatClient,
    drafts_path: Path,
    target: int,
    max_cost_usd: float,
    limit: int | None = None,
    search: Search | None = None,
) -> str:
    """Draft labels until every (dimension, level) cell is full, the candidates run out, the cost
    cap would be passed or `limit` calls were made. Returns the reason it stopped."""
    drafts = {row["row_id"]: row for row in read_jsonl(drafts_path)}
    spent = sum(float(row.get("cost_usd") or 0) for row in drafts.values())
    per_cell = math.ceil(target / (len(DIMENSIONS) * len(LEVELS)))
    counts: Counter[tuple[str, int]] = Counter(
        (row["dimension"], int(row["label"]["score"])) for row in drafts.values() if row.get("label")
    )

    def full(dimension: str) -> bool:
        return all(counts[(dimension, level)] >= per_cell for level in LEVELS)

    calls = errors = 0
    max_tokens = int(settings.get("label_max_tokens", 220))
    for row in pending_rows(candidates, index, settings, drafts, full, search):
        if all(full(dimension) for dimension in DIMENSIONS):
            return "every (dimension, score) cell is full"
        if limit is not None and calls >= limit:
            return f"--limit {limit} reached"
        if spent + client.estimate_cost(row["messages"], max_tokens) > max_cost_usd:
            return f"cost cap reached (${spent:.4f} of ${max_cost_usd:.2f} spent)"
        try:
            record = draft_label(row, client, settings)
        except HostedError as exc:
            errors += 1
            print(f"  hosted model error ({errors}): {exc}")
            if errors >= MAX_CONSECUTIVE_ERRORS:
                return f"{errors} hosted-model errors in a row"
            continue
        errors = 0
        calls += 1
        spent += float(record["cost_usd"])
        append_jsonl(drafts_path, record)
        drafts[record["row_id"]] = record
        if record["label"]:
            counts[(record["dimension"], int(record["label"]["score"]))] += 1
        if calls % 25 == 0:
            print(f"  {calls} drafts this run, ${spent:.4f} spent in total, {sum(counts.values())} accepted")
    return "every cell is full" if all(full(d) for d in DIMENSIONS) else "the candidate ideas ran out"


def rerender(data_dir: Path) -> tuple[int, int]:
    """Rebuild the stored prompts with the scorer's current prompt and rubrics (no model call).
    Returns (rows changed, rows whose label cites an id the new prompt no longer shows)."""
    changed = stale = 0
    for name in ("drafts.jsonl", "all.jsonl"):
        rows = read_jsonl(data_dir / name)
        for row in rows:
            messages = render_row(row)
            if messages != row.get("messages"):
                changed += 1
            row["messages"] = messages
            row["evidence_ids"] = shown_evidence_ids(row.get("evidence") or [], messages)
            row["prompt_version"] = PROMPT_VERSION
            row["rubric_version"] = rubric_version(load_rubric(row["dimension"]))
            cited = (row.get("label") or {}).get("evidence_ids") or []
            row["stale"] = bool(row.get("label")) and not set(cited) <= set(row["evidence_ids"])
            stale += int(row["stale"])
            if not row["stale"]:
                row.pop("stale")
        if rows:
            write_jsonl(data_dir / name, rows)
    return changed, stale


# --------------------------------------------------------------------------- command line


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.build_dataset", description=__doc__.split("\n\n")[0])
    parser.add_argument("--snapshot", help="knowledge-base snapshot: .jsonl or .jsonl.gz of IdeaCards")
    parser.add_argument("--kb-url", help="base URL of a running knowledge base (GET /cards, POST /search)")
    parser.add_argument("--local-retrieval", action="store_true", help="with --kb-url: do not call POST /search")
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--config", default=None, help="default: jobs/finetune/config.yaml")
    parser.add_argument("--target", type=int, help="rows wanted in all.jsonl (default: dataset.target_rows)")
    parser.add_argument("--oversample", type=float, help="candidate ideas = target / 6 x this")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--max-cost-usd", type=float, help="stop before the total spent on drafts passes this")
    parser.add_argument("--limit", type=int, help="at most this many hosted calls in this run")
    parser.add_argument("--dry-run", action="store_true", help="form ideas and prompts, call no model")
    parser.add_argument("--balance-only", action="store_true", help="rewrite all.jsonl from drafts.jsonl, call no model")
    parser.add_argument("--rerender", action="store_true", help="rebuild stored prompts after the scorer prompt changed")
    args = parser.parse_args(argv)
    safe_output()

    try:
        settings = load_config(args.config)["dataset"]
        data_dir = Path(args.data_dir)
        target = args.target or int(settings["target_rows"])
        seed = args.seed if args.seed is not None else int(settings["seed"])
        if args.rerender:
            changed, stale = rerender(data_dir)
            print(f"rerender: {changed} prompt(s) changed, {stale} row(s) now stale (left out of all.jsonl and the split)")
        elif not args.balance_only:
            if not args.snapshot and not args.kb_url:
                parser.error("give --snapshot or --kb-url (or --balance-only / --rerender)")
            http = httpx.Client(timeout=60.0)
            cards = read_snapshot(args.snapshot) if args.snapshot else fetch_cards(args.kb_url, http)
            index = LocalIndex(cards, settings.get("chunking"))
            search = _kb_searcher(str(args.kb_url), http) if args.kb_url and not args.local_retrieval else None
            oversample = args.oversample or float(settings["oversample"])
            wanted = math.ceil(target / len(DIMENSIONS) * oversample)
            candidates = list(itertools.islice(form_candidates(cards, settings, seed), wanted))
            print(f"{len(cards)} cards, {len(index.chunks)} chunks, {len(candidates)} candidate ideas (wanted {wanted})")
            tier = load_tier(str(settings["label_tier"]))
            if args.dry_run:
                return _dry_run(candidates, index, settings, tier, search)
            client = ChatClient.for_tier(tier, client=http)
            max_cost = args.max_cost_usd if args.max_cost_usd is not None else float(settings["max_cost_usd"])
            print(f"drafting labels with {tier.model} (tier {tier.name}), cost cap ${max_cost:.2f}")
            reason = run_drafting(
                candidates, index, settings, client, data_dir / "drafts.jsonl", target, max_cost, args.limit, search
            )
            print(f"drafting stopped: {reason}")
        rows, report = assemble(data_dir, target, seed)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"\n{data_dir / 'all.jsonl'}: {report['total']} rows from {report['ideas']} ideas "
          f"({report['drafts_accepted']} accepted and {report['drafts_rejected']} rejected drafts, "
          f"${report['drafts_cost_usd']:.4f} spent)")
    print(format_distribution(report["by_dimension"]))
    # A score level with no example is reported, not fatal: which levels the drafts reach depends
    # on the cards, and an unattended run must not stop before training because one cell is empty.
    if report["empty_cells"]:
        print("WARNING, SCORE LEVELS WITH NO EXAMPLE: " + ", ".join(report["empty_cells"]))
    if report["meets_course_minimum"]:
        return 0
    print(f"NOT ENOUGH ROWS: {report['total']} of the {COURSE_MIN_ROWS} the course requires.")
    print("Run again with a larger --oversample or --max-cost-usd: finished drafts are not paid for twice.")
    return 1


def _kb_searcher(kb_url: str, http: httpx.Client) -> Search:
    def search(query: str, top_k: int, kinds: Sequence[str]) -> list[EvidenceItem]:
        return kb_search(kb_url, http, query, top_k, kinds)

    return search


def _dry_run(candidates: Sequence[Candidate], index: LocalIndex, settings: Mapping[str, Any], tier: Tier, search: Search | None) -> int:
    estimator = ChatClient(tier.base_url, tier.model, price=tier.price)
    rows = list(pending_rows(candidates, index, settings, {}, search=search))
    cost = sum(estimator.estimate_cost(row["messages"], int(settings.get("label_max_tokens", 220))) for row in rows)
    print(f"dry run: {len(rows)} prompts, estimated upper cost ${cost:.4f} with {tier.model}")
    for key in ("dimension", "scenario", "evidence_mode"):
        print(f"  by {key}: " + ", ".join(f"{name}={count}" for name, count in sorted(Counter(row[key] for row in rows).items())))
    longest = max(rows, key=lambda row: sum(len(m["content"]) for m in row["messages"]), default=None)
    if longest:
        chars = sum(len(m["content"]) for m in longest["messages"])
        print(f"  longest prompt: about {chars // 4} tokens ({chars} characters), row {longest['row_id']}")
        print("  --- example user message ---")
        print(rows[0]["messages"][1]["content"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
