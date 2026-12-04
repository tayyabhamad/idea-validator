"""Compare the base model, the fine-tuned model and the hosted model on the hand-checked test rows.

    python -m iv_finetune.evaluate [--skip-hosted] [--server-url http://<llama.cpp host>:<port>]

Only test rows with `checked: true` are scored. With fewer than `evaluate.min_checked` (60) of
them the command stops and says so. `--allow-unchecked` scores every reserved test row instead,
checked or not, and marks the table "PROVISIONAL: labels not hand-checked"; a provisional table
stays in `output/` and is not copied to `results/`.

All models get exactly the prompt the scorer service sends. The human-corrected score of each
test row is the reference. Output: `output/comparison.json` and `output/comparison.md` (copied to
`results/`, which is tracked by git) with the table the course asks for and one case where the
fine-tuned model did worse than, or no better than, another model.

Replies are cached per model in `output/eval-cache/`, so a stopped run continues where it was
and the hosted model is not paid twice. `--fresh` ignores the cache.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .common import (
    DATA_DIR,
    OUTPUT_DIR,
    RESULTS_DIR,
    PipelineError,
    append_jsonl,
    load_config,
    read_jsonl,
    safe_output,
    stable_hash,
    write_json,
)
from .hosted import ChatClient, HostedError, fallback_tier_name, load_models, load_tier
from .labels import ANSWER_KEYS, answer_schema, parse_answer
from .metrics import mae, mean, median, real_evidence_share, valid_json_rate, within_one

INVALID_ERROR = 6.0  # an invalid reply ranks worse than the largest possible score error (5)
PROVISIONAL = "PROVISIONAL: labels not hand-checked"
LABELS = {
    "base": "Base model",
    "finetuned": "Fine-tuned model (LoRA)",
    "finetuned_gguf": "Fine-tuned model (GGUF on llama.cpp)",
    "hosted": "Hosted model",
}


@dataclass
class Prediction:
    text: str
    latency_s: float
    cost_usd: float = 0.0
    model: str = ""
    error: str = ""


Predict = Callable[[Mapping[str, Any]], Prediction]


# --------------------------------------------------------------------------- data


def load_test_rows(data_dir: Path) -> tuple[list[dict[str, Any]], Counter[tuple[str, int]]]:
    """(test rows as they are in the dataset now, number of training rows per (dimension, score)).
    The test rows were reserved before training; `checked` says which of them a person has checked."""
    manifest_file = data_dir / "split.json"
    if not manifest_file.is_file():
        raise PipelineError(f"{manifest_file} not found: run `python -m iv_finetune.split` first")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    by_id = {row["row_id"]: row for row in read_jsonl(data_dir / "all.jsonl")}
    test_ids = manifest["rows"]["test"]
    rows = [by_id[row_id] for row_id in test_ids if row_id in by_id]
    if len(rows) != len(test_ids):
        raise PipelineError("data/split.json and data/all.jsonl disagree: run `python -m iv_finetune.split` again")
    cells: Counter[tuple[str, int]] = Counter(
        (by_id[row_id]["dimension"], int(by_id[row_id]["label"]["score"])) for row_id in manifest["rows"]["train"] if row_id in by_id
    )
    return rows, cells


def choose_rows(test_rows: Sequence[dict[str, Any]], min_checked: int, allow_unchecked: bool = False) -> tuple[list[dict[str, Any]], bool]:
    """(rows to score, whether the result is provisional). Hand-checked rows only, unless there
    are too few of them and the caller asked for a provisional table over every test row."""
    checked = [row for row in test_rows if row.get("checked")]
    if len(checked) >= min_checked:
        return checked, False
    if not allow_unchecked:
        raise PipelineError(
            f"only {len(checked)} of the {len(test_rows)} test rows are hand-checked and the comparison needs {min_checked}. "
            "Fill the review sheet and run `python -m iv_finetune.review import --sheet <sheet>` first, or pass "
            "--allow-unchecked for a provisional table scored against draft labels"
        )
    return list(test_rows), True


# --------------------------------------------------------------------------- running models


def run_model(name: str, rows: Sequence[Mapping[str, Any]], cache: Path, make_predict: Callable[[], Predict], fresh: bool = False) -> list[dict[str, Any]]:
    """One reply per test row, from the cache where there is one. The predictor is only built
    (a model is only loaded) when a reply is missing."""
    if fresh and cache.is_file():
        cache.unlink()
    done = {entry["key"]: entry for entry in read_jsonl(cache)}
    keys = [stable_hash(row["row_id"], json.dumps(row["messages"], sort_keys=True), length=16) for row in rows]
    missing = [index for index, key in enumerate(keys) if key not in done]
    if missing:
        predict = make_predict()
        print(f"{name}: {len(missing)} row(s) to run")
        for count, index in enumerate(missing, 1):
            prediction = predict(rows[index])
            entry = {"key": keys[index], "row_id": rows[index]["row_id"], **asdict(prediction)}
            append_jsonl(cache, entry)
            done[keys[index]] = entry
            if count % 20 == 0:
                print(f"  {name}: {count}/{len(missing)}")
    return [done[key] for key in keys]


class LocalModel:
    """The base model on this machine, with the adapter attached later for the fine-tuned run."""

    def __init__(self, base_model: str, dtype: str, max_new_tokens: int) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device_name = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"
        self.tokenizer = AutoTokenizer.from_pretrained(base_model)
        self.model = AutoModelForCausalLM.from_pretrained(base_model, dtype=getattr(torch, dtype)).to(self.device)
        self.model.eval()
        self.max_new_tokens = max_new_tokens
        self.name = base_model
        self.warm = False

    def attach_adapter(self, adapter_dir: Path) -> None:
        from peft import PeftModel

        self.model = PeftModel.from_pretrained(self.model, str(adapter_dir))
        self.model.eval()
        self.name = f"{self.name} + {adapter_dir.parent.name}/adapter"
        self.warm = False

    def _generate(self, messages: Sequence[Mapping[str, str]]) -> str:
        inputs = self.tokenizer.apply_chat_template(
            list(messages), add_generation_prompt=True, return_tensors="pt", return_dict=True
        ).to(self.device)
        with self.torch.inference_mode():
            output = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens, do_sample=False)
        if self.device == "cuda":
            self.torch.cuda.synchronize()
        return str(self.tokenizer.decode(output[0][inputs["input_ids"].shape[1] :], skip_special_tokens=True)).strip()

    def predict(self, row: Mapping[str, Any]) -> Prediction:
        if not self.warm:  # the first call pays for start-up work that is not part of a score
            self._generate(row["messages"])
            self.warm = True
        start = time.perf_counter()
        text = self._generate(row["messages"])
        return Prediction(text=text, latency_s=round(time.perf_counter() - start, 3), model=self.name)


def grammar_schema(allowed: Sequence[str]) -> dict[str, Any]:
    """The schema the scorer service gives llama.cpp (`iv_scorer.engine.grammar_schema`): only the
    evidence ids of this request can be cited."""
    schema = answer_schema(integer_score=False)
    schema["properties"]["evidence_ids"] = {"type": "array", "items": {"type": "string", "enum": list(allowed)}, "minItems": 1}
    return schema


def chat_predict(client: ChatClient, temperature: float, max_tokens: int, grammar: bool = False) -> Predict:
    """A predictor for an OpenAI-compatible endpoint: the hosted model or a llama.cpp server."""

    def predict(row: Mapping[str, Any]) -> Prediction:
        schema = grammar_schema(row["evidence_ids"]) if grammar else answer_schema(integer_score=False)
        try:
            reply = client.chat(row["messages"], schema=schema, temperature=temperature, max_tokens=max_tokens)
        except HostedError as exc:
            return Prediction(text="", latency_s=0.0, model=client.model, error=str(exc)[:300])
        return Prediction(reply.content, reply.latency_s, reply.cost_usd, reply.model)

    return predict


# --------------------------------------------------------------------------- scoring


def score_model(rows: Sequence[Mapping[str, Any]], outputs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The row of the comparison table for one model."""
    answers = [parse_answer(output["text"])[0] if output.get("text") else None for output in outputs]
    human = [float(row["label"]["score"]) for row in rows]
    predicted = [float(answer["score"]) if answer else None for answer in answers]
    answered = [output for output in outputs if not output.get("error")]
    return {
        "model": next((str(output["model"]) for output in outputs if output.get("model")), ""),
        "n": len(rows),
        "n_valid": sum(1 for answer in answers if answer),
        "n_errors": len(outputs) - len(answered),
        "mae": mae(predicted, human),
        "within_1": within_one(predicted, human),
        "valid_json_rate": valid_json_rate([answer is not None for answer in answers]),
        "real_evidence_share": real_evidence_share(
            [answer["evidence_ids"] if answer else [] for answer in answers], [row["evidence_ids"] for row in rows]
        ),
        "latency_s_mean": mean([float(output["latency_s"]) for output in answered]),
        "latency_s_median": median([float(output["latency_s"]) for output in answered]),
        "cost_usd_per_score": mean([float(output.get("cost_usd") or 0.0) for output in answered]),
    }


def _error(row: Mapping[str, Any], output: Mapping[str, Any]) -> float:
    answer = parse_answer(output["text"])[0] if output.get("text") else None
    return abs(float(answer["score"]) - float(row["label"]["score"])) if answer else INVALID_ERROR


def _answer_view(row: Mapping[str, Any], output: Mapping[str, Any]) -> dict[str, Any]:
    answer = parse_answer(output["text"])[0] if output.get("text") else None
    shown = set(row["evidence_ids"])
    view: dict[str, Any] = {"valid_json": answer is not None, "error_points": None if answer is None else _error(row, output)}
    if answer:
        view.update({key: answer[key] for key in ANSWER_KEYS})
        view["evidence_ids_not_shown"] = [evidence_id for evidence_id in answer["evidence_ids"] if evidence_id not in shown]
    else:
        view["raw_reply"] = str(output.get("text", ""))[:400]
    return view


def pick_case(
    rows: Sequence[Mapping[str, Any]], outputs: Mapping[str, Sequence[Mapping[str, Any]]], train_cells: Mapping[tuple[str, int], int]
) -> dict[str, Any] | None:
    """The test row where the fine-tuned model lost the most against the better of the other
    models. If it never lost, the row where it was wrong and no better than them. None when the
    fine-tuned model was strictly better on every row it got wrong."""
    others = [name for name in outputs if name not in ("finetuned", "finetuned_gguf")]
    if "finetuned" not in outputs or not others:
        return None
    best: tuple[tuple[bool, float, float], int, str] | None = None
    for index, row in enumerate(rows):
        tuned = _error(row, outputs["finetuned"][index])
        rival = min(others, key=lambda name: _error(row, outputs[name][index]))
        gap = tuned - _error(row, outputs[rival][index])
        if gap < 0 or tuned == 0:
            continue
        rank = (gap > 0, gap, tuned)
        if best is None or rank > best[0]:
            best = (rank, index, rival)
    if best is None:
        return None
    (worse, gap, tuned), index, rival = best
    row = rows[index]
    human = int(row["label"]["score"])
    views = {name: _answer_view(row, outputs[name][index]) for name in outputs}
    tuned_view = views["finetuned"]
    observations = []
    if not tuned_view["valid_json"]:
        observations.append("The fine-tuned model's reply was not valid JSON in the answer format.")
    else:
        difference = float(tuned_view["score"]) - human
        if difference:
            observations.append(f"The fine-tuned model scored {abs(difference):g} point(s) {'above' if difference > 0 else 'below'} the human score.")
        if tuned_view["evidence_ids_not_shown"]:
            observations.append("It cited evidence ids that were not in the prompt: " + ", ".join(tuned_view["evidence_ids_not_shown"]) + ".")
    cells_of_dimension = [count for (dimension, _), count in train_cells.items() if dimension == row["dimension"]]
    observations.append(
        f"The training set holds {train_cells.get((row['dimension'], human), 0)} example(s) of {row['dimension']} at score {human} "
        f"({sum(cells_of_dimension)} for the whole dimension)."
    )
    observations.append(f"The row was built as scenario `{row.get('scenario')}` with `{row.get('evidence_mode')}` evidence ({len(row['evidence_ids'])} item(s) shown).")
    return {
        "kind": "worse" if worse else "no_better",
        "row_id": row["row_id"],
        "dimension": row["dimension"],
        "idea_text": row["idea_text"],
        "evidence_ids_shown": row["evidence_ids"],
        "human": {"score": human, "reason": row["label"]["reason"], "checked_by": row.get("checked_by")},
        "compared_with": rival,
        "gap_points": None if tuned >= INVALID_ERROR else gap,
        "answers": views,
        "observations": observations,
    }


# --------------------------------------------------------------------------- report


def _number(value: Any, pattern: str = "{:.2f}") -> str:
    return "n/a" if value is None else pattern.format(value)


def render_markdown(report: Mapping[str, Any]) -> str:
    test = report["test_set"]
    lines = ["# Scoring model comparison", ""]
    if report.get("provisional"):
        lines += [
            f"> **{PROVISIONAL}**",
            ">",
            f"> {test['checked_rows']} of these {test['rows']} rows were checked by a person. The others are scored against the draft "
            "label a hosted model wrote, so these numbers measure agreement with that model. Do not report them as results.",
            "",
            f"Test set: {test['rows']} reserved rows from {test['ideas']} ideas, {test['checked_rows']} of them hand-checked.",
        ]
    else:
        lines.append(
            f"Test set: {test['rows']} hand-checked rows from {test['ideas']} ideas "
            f"(checked by: {', '.join(test['checked_by']) or 'n/a'}). The human-corrected score is the reference."
        )
    lines += [
        "",
        "| Model | Rows | MAE | Within 1 point | Valid JSON | Real evidence ids | Latency per score | Cost per score |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, row in report["models"].items():
        lines.append(
            f"| {LABELS.get(name, name)}: `{row['model']}` | {row['n_valid']}/{row['n']} | {_number(row['mae'])} | "
            f"{_number(row['within_1'], '{:.1%}')} | {_number(row['valid_json_rate'], '{:.1%}')} | "
            f"{_number(row['real_evidence_share'], '{:.1%}')} | {_number(row['latency_s_mean'])} s | "
            f"{_number(row['cost_usd_per_score'], '${:.6f}')} |"
        )
    lines += ["", *[f"- {note}" for note in report["notes"]], ""]
    case = report.get("failure_case")
    lines.append("## A case where fine-tuning did not help")
    lines.append("")
    if not case:
        lines.append(report.get("failure_case_note") or "No such case was found in this test set.")
        return "\n".join(lines) + "\n"
    verb = "did worse than" if case["kind"] == "worse" else "was wrong and no better than"
    lines += [
        f"Row `{case['row_id']}` ({case['dimension']}): the fine-tuned model {verb} the {LABELS.get(case['compared_with'], case['compared_with']).lower()}.",
        "",
        f"**Idea:** {case['idea_text']}",
        "",
        f"**Human score:** {case['human']['score']} ({case['human']['reason']})",
        "",
        "| Model | Score | Error | Evidence ids cited | Reason |",
        "|---|---|---|---|---|",
    ]
    for name, view in case["answers"].items():
        if view["valid_json"]:
            lines.append(
                f"| {LABELS.get(name, name)} | {view['score']:g} | {view['error_points']:g} | "
                f"{', '.join(view['evidence_ids']) or 'none'} | {str(view['reason']).replace('|', '/')} |"
            )
        else:
            lines.append(f"| {LABELS.get(name, name)} | invalid | n/a | n/a | `{view['raw_reply'][:160].replace('|', '/')}` |")
    lines += ["", "What the numbers show:", "", *[f"- {item}" for item in case["observations"]], ""]
    return "\n".join(lines) + "\n"


def build_report(
    rows: Sequence[Mapping[str, Any]],
    outputs: Mapping[str, Sequence[Mapping[str, Any]]],
    train_cells: Mapping[tuple[str, int], int],
    notes: Sequence[str],
    provisional: bool = False,
) -> dict[str, Any]:
    case = pick_case(rows, outputs, train_cells)
    report: dict[str, Any] = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "provisional": provisional,
        "label_status": PROVISIONAL if provisional else "hand-checked",
        "test_set": {
            "rows": len(rows),
            "checked_rows": sum(1 for row in rows if row.get("checked")),
            "ideas": len({row["idea_id"] for row in rows}),
            "checked_by": sorted({str(row.get("checked_by")) for row in rows if row.get("checked_by")}),
            "corrected_rows": sum(1 for row in rows if row.get("corrected")),
        },
        "models": {name: score_model(rows, model_outputs) for name, model_outputs in outputs.items()},
        "notes": list(notes),
        "failure_case": case,
    }
    if case is None:
        report["failure_case_note"] = (
            "The fine-tuned model was not run, or there was nothing to compare it with."
            if "finetuned" not in outputs or len(outputs) < 2
            else "On every test row the fine-tuned model was either right or strictly closer to the human score than the other models."
        )
    return report


# --------------------------------------------------------------------------- command line


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.evaluate", description="Compare base, fine-tuned and hosted models.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--adapter-dir", help="default: the adapter named in output/latest.json")
    parser.add_argument("--skip-base", action="store_true")
    parser.add_argument("--skip-finetuned", action="store_true")
    parser.add_argument("--skip-hosted", action="store_true")
    parser.add_argument("--hosted-tier", help="tier in config/models.yaml (default: the scorer's fallback tier)")
    parser.add_argument("--server-url", help="also test the GGUF on a running llama.cpp server (its base URL)")
    parser.add_argument("--fresh", action="store_true", help="ignore cached replies")
    parser.add_argument(
        "--allow-unchecked", action="store_true",
        help="with too few hand-checked rows: score every reserved test row and mark the table provisional",
    )
    args = parser.parse_args(argv)
    safe_output()

    try:
        config = load_config(args.config)
        settings = config["evaluate"]
        data_dir, output_dir = Path(args.data_dir), Path(args.output_dir)
        test_rows, train_cells = load_test_rows(data_dir)
        rows, provisional = choose_rows(test_rows, int(settings.get("min_checked", 60)), args.allow_unchecked)
        if not rows:
            raise PipelineError("the test set is empty: reserve rows with `python -m iv_finetune.review export`, then split and train again")
        if provisional:
            print(f"{PROVISIONAL} ({sum(1 for row in rows if row.get('checked'))} of {len(rows)} rows checked)")
        base_model = str(config["base_model"])
        max_tokens, temperature = int(settings["max_new_tokens"]), float(settings["temperature"])
        cache_dir = output_dir / "eval-cache"
        outputs: dict[str, list[dict[str, Any]]] = {}
        notes = ["MAE and within-1 are taken over the rows with a valid reply; read them next to the valid-JSON rate."]
        local: list[LocalModel] = []

        def local_model() -> LocalModel:
            if not local:
                local.append(LocalModel(base_model, str(config["train"].get("dtype", "bfloat16")), max_tokens))
            return local[0]

        if not args.skip_base:
            outputs["base"] = run_model(
                "base", rows, cache_dir / f"base-{stable_hash(base_model)}.jsonl", lambda: local_model().predict, args.fresh
            )
        if not args.skip_finetuned:
            adapter_dir = Path(args.adapter_dir) if args.adapter_dir else _latest_adapter(output_dir)

            def tuned() -> Predict:
                model = local_model()
                model.attach_adapter(adapter_dir)
                return model.predict

            outputs["finetuned"] = run_model(
                "finetuned", rows, cache_dir / f"finetuned-{stable_hash(base_model, adapter_dir)}.jsonl", tuned, args.fresh
            )
        if local:
            notes.append(f"Local latency was measured on {local[0].device_name} with greedy decoding, one row at a time, after a warm-up call.")
        else:
            notes.append("Local replies came from the cache; their latency is from the run that produced them.")
        notes.append("Local cost per score is 0: no provider is paid, and electricity is not counted.")
        if args.server_url:
            server = ChatClient(args.server_url.rstrip("/") + "/v1", "scorer")
            outputs["finetuned_gguf"] = run_model(
                "finetuned_gguf", rows, cache_dir / f"gguf-{stable_hash(args.server_url)}.jsonl",
                lambda: chat_predict(server, temperature, max_tokens, grammar=True), args.fresh,
            )
            notes.append("The GGUF row is the quantised model on llama.cpp with the service's JSON grammar, so only shown ids can be cited.")
        if not args.skip_hosted:
            models = load_models()
            tier = load_tier(args.hosted_tier or str(settings.get("hosted_tier") or "") or fallback_tier_name(models), models)
            hosted = ChatClient.for_tier(tier)
            outputs["hosted"] = run_model(
                "hosted", rows, cache_dir / f"hosted-{stable_hash(tier.model)}.jsonl",
                lambda: chat_predict(hosted, temperature, max_tokens), args.fresh,
            )
            notes.append(f"Hosted model: tier `{tier.name}` of config/models.yaml through OpenRouter. Latency includes the network; cost is the provider's figure.")
            if any(str(row.get("draft_model", "")).startswith(tier.model) for row in rows):
                notes.append("The hosted model also drafted these labels before they were hand-checked, which favours it.")
        if not outputs:
            raise PipelineError("every model was skipped")
        report = build_report(rows, outputs, train_cells, notes, provisional)
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output_dir / "comparison.json", report)
        (output_dir / "comparison.md").write_text(render_markdown(report), encoding="utf-8")
        if not provisional:  # only a table scored against hand-checked labels goes into the tracked directory
            RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            for name in ("comparison.json", "comparison.md"):
                shutil.copyfile(output_dir / name, RESULTS_DIR / name)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ImportError as exc:
        print(f"error: {exc}. Install PyTorch and requirements-train.txt first (see README).", file=sys.stderr)
        return 2
    print(render_markdown(report))
    copied = "not copied to results/: provisional" if provisional else f"copied to {RESULTS_DIR}"
    print(f"written: {output_dir / 'comparison.md'} and comparison.json ({copied})")
    return 0


def _latest_adapter(output_dir: Path) -> Path:
    pointer = output_dir / "latest.json"
    if not pointer.is_file():
        raise PipelineError(f"{pointer} not found: run `python -m iv_finetune.train` first, or pass --adapter-dir")
    return Path(json.loads(pointer.read_text(encoding="utf-8"))["adapter_dir"])


if __name__ == "__main__":
    raise SystemExit(main())
