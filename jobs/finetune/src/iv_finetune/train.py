"""Train the LoRA adapter (docs/research/01-fine-tuning.md, section 4).

    python -m iv_finetune.train

TRL `SFTTrainer` on the `messages` files written by `split`, PEFT LoRA on every linear layer,
bf16 weights, loss on the assistant's JSON answer only. Runs natively on Windows.

The two traps of the training library are handled here:
  1. TRL loads the model in float32 unless `model_init_kwargs={"dtype": ...}` is given.
  2. `max_length` defaults to 1024 and truncation keeps the start, so a long example would lose
     its answer. Every example is measured first and `max_length` is raised to fit the longest.

Hyperparameters come from `jobs/finetune/config.yaml`. They are written, with the loss curve, to
`output/run-<timestamp>/settings.json` and copied to `results/settings.json`.
"""

from __future__ import annotations

import argparse
import gc
import os
import shutil
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from .common import (
    DATA_DIR,
    OUTPUT_DIR,
    RESULTS_DIR,
    PipelineError,
    file_sha256,
    load_config,
    read_jsonl,
    safe_output,
    write_json,
)

LIBRARIES = ("torch", "transformers", "trl", "peft", "datasets", "accelerate")


# --------------------------------------------------------------------------- pure helpers (unit-tested)


def token_count(encoded: Any) -> int:
    """Length of what `apply_chat_template(..., tokenize=True)` returned, whatever its shape."""
    if isinstance(encoded, Mapping):
        encoded = encoded["input_ids"]
    if hasattr(encoded, "tolist"):
        encoded = encoded.tolist()
    if encoded and isinstance(encoded[0], list | tuple):
        encoded = encoded[0]
    return len(encoded)


def longest_example(tokenizer: Any, rows: Sequence[Mapping[str, Any]]) -> int:
    """Tokens in the longest example once the chat template is applied (system + user + assistant)."""
    return max((token_count(tokenizer.apply_chat_template(row["messages"], tokenize=True)) for row in rows), default=0)


def choose_max_length(longest: int, configured: int, cap: int, margin: int = 16) -> int:
    """A `max_length` under which no example is truncated. Raised above the configured value
    when needed, and refused above `cap`, where an 8 GB card would run out of memory."""
    needed = longest + margin
    if needed > cap:
        raise PipelineError(
            f"the longest example has {longest} tokens; with a margin of {margin} that is above train.max_length_cap "
            f"({cap}). Shorten the evidence (dataset.max_evidence) or raise the cap in config.yaml"
        )
    return max(configured, needed)


def batch_plan(batch_size: int, accumulation: int) -> list[tuple[int, int]]:
    """(batch size, gradient accumulation) to try in order. Each step halves the batch and doubles
    the accumulation, so the effective batch stays the same."""
    plan = [(batch_size, accumulation)]
    while batch_size > 1:
        batch_size, accumulation = max(1, batch_size // 2), accumulation * 2
        plan.append((batch_size, accumulation))
    return plan


def loss_curve(log_history: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The trainer's log split into the training loss per logging step and the validation loss per epoch."""
    train = [
        {"step": entry.get("step"), "epoch": entry.get("epoch"), "loss": entry["loss"], "learning_rate": entry.get("learning_rate")}
        for entry in log_history if "loss" in entry
    ]
    validation = [
        {"step": entry.get("step"), "epoch": entry.get("epoch"), "eval_loss": entry["eval_loss"]}
        for entry in log_history if "eval_loss" in entry
    ]
    return {"train": train, "validation": validation}


def library_versions() -> dict[str, str]:
    from importlib import metadata

    versions = {}
    for name in LIBRARIES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


# --------------------------------------------------------------------------- training


def run_training(config: Mapping[str, Any], data_dir: Path, output_dir: Path, allow_cpu: bool = False) -> Path:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoTokenizer, TrainerCallback
    from trl import SFTConfig, SFTTrainer

    train_file, val_file = data_dir / "train.jsonl", data_dir / "val.jsonl"
    train_rows, val_rows = read_jsonl(train_file), read_jsonl(val_file)
    if not train_rows:
        raise PipelineError(f"{train_file} is missing or empty: run `python -m iv_finetune.split` first")
    if not torch.cuda.is_available() and not allow_cpu:
        raise PipelineError(
            "CUDA is not available. Install the CUDA build of PyTorch (see README) or pass --allow-cpu to train slowly"
        )

    base_model = str(config["base_model"])
    settings = dict(config["train"])
    arguments = dict(settings.get("args") or {})
    tokenizer = AutoTokenizer.from_pretrained(base_model)
    longest = longest_example(tokenizer, [*train_rows, *val_rows])
    max_length = choose_max_length(
        longest, int(settings["max_length"]), int(settings["max_length_cap"]), int(settings.get("max_length_margin", 16))
    )
    print(f"longest example: {longest} tokens, max_length: {max_length}")

    run_dir = output_dir / f"run-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    gpu = (
        {"name": torch.cuda.get_device_name(0), "vram_gb": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1)}
        if torch.cuda.is_available() else None
    )
    record: dict[str, Any] = {
        "status": "started",
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "finetune_version": config.get("finetune_version"),
        "base_model": base_model,
        "lora": dict(config["lora"]),
        "train": settings,
        "data": {
            "train_rows": len(train_rows), "val_rows": len(val_rows), "longest_example_tokens": longest,
            "train_sha256": file_sha256(train_file), "val_sha256": file_sha256(val_file) if val_rows else None,
        },
        "versions": library_versions(),
        "gpu": gpu,
    }
    write_json(run_dir / "settings.json", record)

    class PrintValidationLoss(TrainerCallback):  # type: ignore[misc]
        def on_evaluate(self, args: Any, state: Any, control: Any, metrics: Any = None, **kwargs: Any) -> None:
            if metrics and "eval_loss" in metrics:
                print(f"epoch {state.epoch:.2f}: validation loss {metrics['eval_loss']:.4f}", flush=True)

    pick_best = bool(settings.get("pick_best_epoch", True)) and bool(val_rows)
    arguments.update(
        output_dir=str(run_dir / "checkpoints"),
        model_init_kwargs={"dtype": getattr(torch, str(settings.get("dtype", "bfloat16")))},  # trap 1
        max_length=max_length,  # trap 2
        assistant_only_loss=bool(settings.get("assistant_only_loss", True)),
    )
    if not val_rows:
        arguments["eval_strategy"] = "no"
    if pick_best:
        arguments.update(load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False)
    if not sys.stdout.isatty():
        arguments["disable_tqdm"] = True  # plain log lines when the output goes to a file

    train_set = Dataset.from_list([{"messages": row["messages"]} for row in train_rows])
    val_set = Dataset.from_list([{"messages": row["messages"]} for row in val_rows]) if val_rows else None
    out_of_memory = getattr(torch, "OutOfMemoryError", RuntimeError)
    trainer: Any = None
    started = time.perf_counter()
    plan = batch_plan(int(arguments["per_device_train_batch_size"]), int(arguments["gradient_accumulation_steps"]))
    for attempt, (batch_size, accumulation) in enumerate(plan):
        arguments.update(per_device_train_batch_size=batch_size, gradient_accumulation_steps=accumulation)
        arguments["per_device_eval_batch_size"] = min(int(arguments.get("per_device_eval_batch_size", batch_size)), batch_size)
        print(f"training: batch {batch_size} x accumulation {accumulation}, {len(train_rows)} train and {len(val_rows)} validation rows")
        try:
            trainer = SFTTrainer(
                model=base_model,
                args=SFTConfig(**arguments),
                train_dataset=train_set,
                eval_dataset=val_set,
                peft_config=LoraConfig(**config["lora"]),
            )
            _check_assistant_mask(trainer, arguments["assistant_only_loss"])
            trainer.add_callback(PrintValidationLoss())
            trainer.train()
            break
        except out_of_memory as exc:
            if "out of memory" not in str(exc).lower() or attempt == len(plan) - 1:
                raise
            print(f"out of GPU memory at batch {batch_size}; trying a smaller batch")
            trainer = None
            gc.collect()
            torch.cuda.empty_cache()

    adapter_dir = run_dir / "adapter"
    trainer.save_model(str(adapter_dir))  # the adapter only: a few tens of MB
    curve = loss_curve(trainer.state.log_history)
    record.update(
        status="finished",
        finished_at=datetime.now().isoformat(timespec="seconds"),
        train_runtime_s=round(time.perf_counter() - started, 1),
        effective={
            "max_length": max_length,
            "per_device_train_batch_size": arguments["per_device_train_batch_size"],
            "gradient_accumulation_steps": arguments["gradient_accumulation_steps"],
        },
        best_checkpoint=getattr(trainer.state, "best_model_checkpoint", None),
        best_validation_loss=getattr(trainer.state, "best_metric", None),
        adapter_dir=str(adapter_dir),
        loss_curve=curve,
    )
    write_json(run_dir / "settings.json", record)
    write_json(output_dir / "latest.json", {"run_dir": str(run_dir), "adapter_dir": str(adapter_dir), "base_model": base_model})
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(run_dir / "settings.json", RESULTS_DIR / "settings.json")

    print("\nvalidation loss per epoch")
    for entry in curve["validation"]:
        print(f"  epoch {entry['epoch']:.2f}: {entry['eval_loss']:.4f}")
    if record["best_validation_loss"] is not None:
        print(f"kept the adapter with validation loss {record['best_validation_loss']:.4f}")
    print(f"adapter: {adapter_dir}\nsettings: {run_dir / 'settings.json'} (copied to {RESULTS_DIR / 'settings.json'})")
    return run_dir


def _check_assistant_mask(trainer: Any, assistant_only: bool) -> None:
    """With `assistant_only_loss`, the loss must cover some tokens. A chat template without
    generation markers gives an all-zero mask, and the model would learn nothing."""
    dataset: Any = getattr(trainer, "train_dataset", None)
    columns = getattr(dataset, "column_names", None) or []
    if assistant_only and "assistant_masks" in columns and not any(dataset[0]["assistant_masks"]):
        raise PipelineError(
            "assistant_only_loss is on but no token of the first example is marked as the assistant's. "
            "The chat template of this model has no generation markers that TRL knows"
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.train", description="Train the LoRA adapter.")
    parser.add_argument("--config", default=None, help="default: jobs/finetune/config.yaml")
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--allow-cpu", action="store_true")
    args = parser.parse_args(argv)
    safe_output()
    try:
        run_training(load_config(args.config), Path(args.data_dir), Path(args.output_dir), args.allow_cpu)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ImportError as exc:
        print(f"error: {exc}. Install PyTorch and requirements-train.txt first (see README).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
