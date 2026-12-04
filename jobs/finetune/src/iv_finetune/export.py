"""Merge the adapter into the base model and convert the result to GGUF.

    python -m iv_finetune.export [--llama-cpp-dir C:\\path\\to\\llama.cpp]

Route A of docs/research/01-fine-tuning.md, section 5: merge with PEFT into a bf16 base, then
`convert_hf_to_gguf.py --outtype bf16`, then `llama-quantize ... Q4_K_M`.

The two llama.cpp commands are always written to `<run>/gguf_commands.ps1`. They are run here
only when both tools are found (`--llama-cpp-dir`, the LLAMA_CPP_DIR variable, or PATH);
otherwise they are printed for you to run. Nothing this script writes belongs in git.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .common import OUTPUT_DIR, PipelineError, load_config, safe_output, write_json

LLAMA_DIR_VARIABLE = "$env:LLAMA_CPP_DIR"
_QUANTIZE_PLACES = ("", "build/bin/Release", "build/bin", "bin")


def find_tools(llama_cpp_dir: str | None) -> tuple[str | None, str | None]:
    """(path of convert_hf_to_gguf.py, path of llama-quantize), each None when not found."""
    directory = llama_cpp_dir or os.environ.get("LLAMA_CPP_DIR") or ""
    convert = shutil.which("convert_hf_to_gguf.py")
    quantize = shutil.which("llama-quantize")
    if directory:
        script = Path(directory) / "convert_hf_to_gguf.py"
        convert = str(script) if script.is_file() else convert
        for place in _QUANTIZE_PLACES:
            for name in ("llama-quantize.exe", "llama-quantize"):
                candidate = Path(directory) / place / name
                if candidate.is_file():
                    quantize = quantize or str(candidate)
    return convert, quantize


def gguf_commands(
    merged_dir: Path, out_dir: Path, settings: Mapping[str, Any], convert: str | None, quantize: str | None, python: str
) -> list[list[str]]:
    """The exact conversion and quantisation commands, as argument lists."""
    name, outtype, quantisation = str(settings["name"]), str(settings["outtype"]), str(settings["quantisation"])
    full = out_dir / f"{name}-{outtype}.gguf"
    return [
        [python, convert or f"{LLAMA_DIR_VARIABLE}\\convert_hf_to_gguf.py", str(merged_dir), "--outfile", str(full), "--outtype", outtype],
        [quantize or "llama-quantize", str(full), str(out_dir / f"{name}-{quantisation}.gguf"), quantisation],
    ]


def powershell_line(command: Sequence[str]) -> str:
    """One command as a PowerShell line. Paths with spaces are quoted; the LLAMA_CPP_DIR
    placeholder stays in double quotes so PowerShell fills it in."""
    parts = []
    for argument in command:
        if LLAMA_DIR_VARIABLE in argument:
            parts.append(f'"{argument}"')
        else:
            parts.append("'" + argument.replace("'", "''") + "'")
    return "& " + " ".join(parts)


def merge(base_model: str, adapter_dir: Path, merged_dir: Path, dtype: str) -> None:
    """Load the base model un-quantised, attach the adapter, merge, save with the base tokenizer
    (the base tokenizer keeps the original chat template for serving)."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    base = AutoModelForCausalLM.from_pretrained(base_model, dtype=getattr(torch, dtype))
    merged = PeftModel.from_pretrained(base, str(adapter_dir)).merge_and_unload()
    merged.save_pretrained(str(merged_dir))
    AutoTokenizer.from_pretrained(base_model).save_pretrained(str(merged_dir))


def latest_run(output_dir: Path) -> dict[str, Any]:
    pointer = output_dir / "latest.json"
    if not pointer.is_file():
        raise PipelineError(f"{pointer} not found: run `python -m iv_finetune.train` first")
    found = json.loads(pointer.read_text(encoding="utf-8"))
    if not isinstance(found, dict):
        raise PipelineError(f"{pointer} is not a JSON object")
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m iv_finetune.export", description="Merge the adapter and convert to GGUF.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--run-dir", help="default: the run named in output/latest.json")
    parser.add_argument("--llama-cpp-dir", help="llama.cpp checkout or release folder (or set LLAMA_CPP_DIR)")
    parser.add_argument("--skip-merge", action="store_true", help="the merged model already exists; only convert")
    parser.add_argument("--no-run", action="store_true", help="write and print the commands, do not run them")
    args = parser.parse_args(argv)
    safe_output()

    try:
        config = load_config(args.config)
        output_dir = Path(args.output_dir)
        latest = latest_run(output_dir)
        run_dir = Path(args.run_dir) if args.run_dir else Path(latest["run_dir"])
        adapter_dir, merged_dir = run_dir / "adapter", run_dir / "merged"
        if not args.skip_merge:
            if not adapter_dir.is_dir():
                raise PipelineError(f"{adapter_dir} not found: run `python -m iv_finetune.train` first")
            print(f"merging {adapter_dir} into {config['base_model']}")
            merge(str(config["base_model"]), adapter_dir, merged_dir, str(config["train"].get("dtype", "bfloat16")))
        convert, quantize = find_tools(args.llama_cpp_dir)
        commands = gguf_commands(merged_dir, run_dir, config["export"], convert, quantize, sys.executable)
        lines = [powershell_line(command) for command in commands]
        script = run_dir / "gguf_commands.ps1"
        script.write_text(
            "# GGUF conversion and quantisation (llama.cpp). Set $env:LLAMA_CPP_DIR if a path below uses it.\n"
            + "\n".join(lines) + "\n",
            encoding="utf-8",
        )
        gguf = commands[1][2]
        write_json(output_dir / "latest.json", {**latest, "run_dir": str(run_dir), "merged_dir": str(merged_dir), "gguf": gguf})
        if convert and quantize and not args.no_run:
            for command in commands:
                print("running: " + powershell_line(command))
                if subprocess.run(command, check=False).returncode != 0:
                    raise PipelineError(f"command failed: {powershell_line(command)}")
            print(f"GGUF written: {gguf}")
        else:
            missing = [name for name, tool in (("convert_hf_to_gguf.py", convert), ("llama-quantize", quantize)) if not tool]
            if missing:
                print(f"not found: {', '.join(missing)}. Give --llama-cpp-dir or set LLAMA_CPP_DIR to run them here.")
            print(f"merged model: {merged_dir}\nrun these two commands (also in {script}):")
            for line in lines:
                print("  " + line)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ImportError as exc:
        print(f"error: {exc}. Install PyTorch and requirements-train.txt first (see README).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
