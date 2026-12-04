"""Training helpers, the GGUF commands, the hosted client and the comparison report.

No model is loaded: the heavy libraries are not even imported by these modules until a function
that needs them runs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from iv_finetune import evaluate
from iv_finetune.common import JOB_DIR, PipelineError, read_jsonl, write_json, write_jsonl
from iv_finetune.evaluate import (
    PROVISIONAL,
    Prediction,
    build_report,
    choose_rows,
    load_test_rows,
    pick_case,
    render_markdown,
    run_model,
    score_model,
)
from iv_finetune.export import LLAMA_DIR_VARIABLE, find_tools, gguf_commands, powershell_line
from iv_finetune.export import main as export_main
from iv_finetune.hosted import ChatClient, HostedError, Tier, load_tier
from iv_finetune.review import apply_sheet, reserve
from iv_finetune.split import Labelled, leak_check, split_rows, write_split
from iv_finetune.train import batch_plan, choose_max_length, longest_example, loss_curve, token_count

# --------------------------------------------------------------------------- platform


def test_hub_kernels_are_off_unless_the_environment_asks_for_them() -> None:
    """On Windows the kernels transformers would load need `triton`, which does not exist there."""
    code = "import os, iv_finetune; print(os.environ['USE_HUB_KERNELS'])"
    env = {key: value for key, value in os.environ.items() if key != "USE_HUB_KERNELS"}
    env["PYTHONPATH"] = str(JOB_DIR / "src")
    run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "NO"
    run = subprocess.run([sys.executable, "-c", code], env={**env, "USE_HUB_KERNELS": "YES"},
                         capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "YES"  # a choice made outside is kept


# --------------------------------------------------------------------------- train helpers


class FakeTokenizer:
    def apply_chat_template(self, messages: list[dict[str, str]], tokenize: bool = True) -> dict[str, list[int]]:
        return {"input_ids": [0] * sum(len(message["content"].split()) + 3 for message in messages)}


def test_token_count_accepts_every_shape_a_tokenizer_returns() -> None:
    assert token_count([1, 2, 3]) == 3
    assert token_count([[1, 2, 3, 4]]) == 4
    assert token_count({"input_ids": [1, 2]}) == 2
    assert token_count([]) == 0


def test_longest_example_counts_all_three_messages() -> None:
    short = {"messages": [{"role": "system", "content": "a b"}, {"role": "user", "content": "c"}, {"role": "assistant", "content": "d"}]}
    long = {"messages": [{"role": "system", "content": "a b"}, {"role": "user", "content": "c " * 50}, {"role": "assistant", "content": "d e f"}]}
    assert longest_example(FakeTokenizer(), [short, long]) == 2 + 50 + 3 + 9
    assert longest_example(FakeTokenizer(), []) == 0


def test_max_length_is_raised_to_fit_the_longest_example_and_capped() -> None:
    assert choose_max_length(900, 2048, 4096) == 2048
    assert choose_max_length(2500, 2048, 4096, margin=16) == 2516  # never truncate the answer off the end
    with pytest.raises(PipelineError, match="max_length_cap"):
        choose_max_length(4090, 2048, 4096, margin=16)


def test_batch_plan_keeps_the_effective_batch() -> None:
    assert batch_plan(4, 4) == [(4, 4), (2, 8), (1, 16)]
    assert batch_plan(1, 16) == [(1, 16)]


def test_loss_curve_separates_training_and_validation_loss() -> None:
    history = [
        {"loss": 1.9, "learning_rate": 2e-4, "epoch": 0.3, "step": 5},
        {"eval_loss": 1.2, "epoch": 1.0, "step": 18},
        {"loss": 0.8, "learning_rate": 1e-4, "epoch": 1.3, "step": 25},
        {"eval_loss": 0.9, "epoch": 2.0, "step": 36},
        {"train_runtime": 99.0, "epoch": 2.0, "step": 36},
    ]
    curve = loss_curve(history)
    assert [point["loss"] for point in curve["train"]] == [1.9, 0.8]
    assert curve["validation"] == [{"step": 18, "epoch": 1.0, "eval_loss": 1.2}, {"step": 36, "epoch": 2.0, "eval_loss": 0.9}]


def test_importing_the_pipeline_does_not_import_the_heavy_libraries() -> None:
    code = (
        "import sys; import iv_finetune.train, iv_finetune.export, iv_finetune.evaluate, iv_finetune.build_dataset; "
        "print([name for name in ('torch', 'transformers', 'peft', 'trl', 'datasets') if name in sys.modules])"
    )
    environment = {**os.environ, "PYTHONPATH": str(JOB_DIR / "src")}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=environment, check=True)
    assert done.stdout.strip() == "[]"


# --------------------------------------------------------------------------- export

EXPORT = {"name": "scorer", "outtype": "bf16", "quantisation": "Q4_K_M"}


def test_gguf_commands_are_the_two_llama_cpp_steps() -> None:
    merged, out = Path("run") / "merged", Path("run")
    convert, quantise = gguf_commands(merged, out, EXPORT, "C:/llama.cpp/convert_hf_to_gguf.py", "C:/llama.cpp/llama-quantize.exe", "python")
    assert convert == ["python", "C:/llama.cpp/convert_hf_to_gguf.py", str(merged), "--outfile", str(out / "scorer-bf16.gguf"), "--outtype", "bf16"]
    assert quantise == ["C:/llama.cpp/llama-quantize.exe", str(out / "scorer-bf16.gguf"), str(out / "scorer-Q4_K_M.gguf"), "Q4_K_M"]


def test_commands_without_the_tools_use_a_placeholder_powershell_expands() -> None:
    convert, quantise = gguf_commands(Path("m"), Path("o"), EXPORT, None, None, "C:/Program Files/py/python.exe")
    line = powershell_line(convert)
    assert line.startswith("& 'C:/Program Files/py/python.exe' ")
    assert f'"{LLAMA_DIR_VARIABLE}\\convert_hf_to_gguf.py"' in line  # double quotes: the variable is filled in
    assert powershell_line(["it's"]) == "& 'it''s'"
    assert quantise[0] == "llama-quantize"


def test_find_tools_looks_in_a_llama_cpp_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.delenv("LLAMA_CPP_DIR", raising=False)
    assert find_tools(None) == (None, None)
    (tmp_path / "build" / "bin" / "Release").mkdir(parents=True)
    (tmp_path / "convert_hf_to_gguf.py").write_text("", encoding="utf-8")
    (tmp_path / "build" / "bin" / "Release" / "llama-quantize.exe").write_text("", encoding="utf-8")
    convert, quantise = find_tools(str(tmp_path))
    assert convert == str(tmp_path / "convert_hf_to_gguf.py")
    assert quantise == str(tmp_path / "build" / "bin" / "Release" / "llama-quantize.exe")


def test_export_writes_the_commands_without_running_them(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = tmp_path / "run-1"
    (run / "merged").mkdir(parents=True)
    write_json(tmp_path / "latest.json", {"run_dir": str(run), "adapter_dir": str(run / "adapter")})
    assert export_main(["--output-dir", str(tmp_path), "--skip-merge", "--no-run"]) == 0
    script = (run / "gguf_commands.ps1").read_text(encoding="utf-8")
    assert "--outtype' 'bf16'" in script and "'Q4_K_M'" in script and "scorer-Q4_K_M.gguf" in script
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))["gguf"].endswith("scorer-Q4_K_M.gguf")
    assert "run these two commands" in capsys.readouterr().out


def test_export_without_a_training_run_says_what_to_do(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert export_main(["--output-dir", str(tmp_path), "--no-run"]) == 2
    assert "iv_finetune.train" in capsys.readouterr().err


# --------------------------------------------------------------------------- hosted client

MESSAGES = [{"role": "system", "content": "score it"}, {"role": "user", "content": "idea"}]
URL = "https://hosted.test/api/v1"


def _client(**kwargs: Any) -> ChatClient:
    return ChatClient(URL, "vendor/model", api_key="sk-secret-123", openrouter=True, sleep=lambda _s: None, **kwargs)


@respx.mock
def test_hosted_call_sends_the_schema_and_reads_the_cost() -> None:
    route = respx.post(f"{URL}/chat/completions").mock(return_value=httpx.Response(200, json={
        "model": "vendor/model-0711", "choices": [{"message": {"content": '{"score": 3}'}}],
        "usage": {"prompt_tokens": 400, "completion_tokens": 30, "cost": 0.00021},
    }))
    reply = _client(fallbacks=("vendor/spare",)).chat(MESSAGES, schema={"type": "object"}, temperature=0.2, max_tokens=220)
    assert (reply.content, reply.model, reply.cost_usd, reply.tokens_in) == ('{"score": 3}', "vendor/model-0711", 0.00021, 400)
    sent = json.loads(route.calls.last.request.content)
    assert sent["models"] == ["vendor/model", "vendor/spare"] and sent["provider"] == {"require_parameters": True}
    assert sent["response_format"]["json_schema"]["strict"] is True and sent["max_tokens"] == 220
    assert sent["temperature"] == 0.2 and "reasoning" not in sent
    assert route.calls.last.request.headers["authorization"] == "Bearer sk-secret-123"


@respx.mock
def test_hosted_call_follows_the_tier_settings() -> None:
    """A tier with temperature: false and reasoning: false (config/models.yaml) changes the request."""
    route = respx.post(f"{URL}/chat/completions").mock(return_value=httpx.Response(200, json={
        "choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 1},
    }))
    _client(send_temperature=False, reasoning=False).chat(MESSAGES, schema={"type": "object"}, temperature=0.2)
    sent = json.loads(route.calls.last.request.content)
    assert "temperature" not in sent and sent["reasoning"] == {"enabled": False}


def test_load_tier_reads_the_request_settings() -> None:
    from iv_finetune.hosted import load_tier

    models = {"tiers": {"agent": {"model": "a/one", "temperature": False, "reasoning": False}, "bulk": {"model": "a/two"}}}
    agent, bulk = load_tier("agent", models), load_tier("bulk", models)
    assert (agent.temperature, agent.reasoning) == (False, False)
    assert (bulk.temperature, bulk.reasoning) == (True, True)


@respx.mock
def test_hosted_cost_falls_back_to_the_price_table() -> None:
    respx.post(f"{URL}/chat/completions").mock(return_value=httpx.Response(200, json={
        "choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
    }))
    reply = _client(price=lambda _model: (0.5, 2.0)).chat(MESSAGES)
    assert reply.cost_usd == pytest.approx((1000 * 0.5 + 100 * 2.0) / 1_000_000)


@respx.mock
def test_hosted_call_retries_a_busy_provider_then_gives_up_without_leaking_the_key() -> None:
    route = respx.post(f"{URL}/chat/completions").mock(side_effect=[
        httpx.Response(429, json={"error": {"message": "slow down"}}),
        httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]}),
    ])
    assert _client().chat(MESSAGES).content == "ok" and route.call_count == 2

    respx.post(f"{URL}/chat/completions").mock(return_value=httpx.Response(401, json={"error": {"message": "bad key sk-secret-123"}}))
    with pytest.raises(HostedError) as failure:
        _client().chat(MESSAGES)
    assert "sk-secret-123" not in str(failure.value) and "401" in str(failure.value)


def test_tier_comes_from_the_models_file_and_the_key_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    models = {"base_url": "https://hosted.test/api/v1/", "tiers": {"bulk": {"model": "vendor/small", "fallbacks": ["vendor/spare"]}},
              "prices": {"vendor/small": {"in": 0.1, "out": 0.4}}}
    tier = load_tier("bulk", models)
    assert tier == Tier("bulk", "vendor/small", ("vendor/spare",), "https://hosted.test/api/v1", {"vendor/small": (0.1, 0.4)})
    assert tier.price("vendor/small-0711") == (0.1, 0.4)
    with pytest.raises(PipelineError, match="not in config/models.yaml"):
        load_tier("huge", models)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(PipelineError, match="OPENROUTER_API_KEY is not set"):
        ChatClient.for_tier(tier)


# --------------------------------------------------------------------------- comparison report


def answer(row: dict[str, Any], score: float, ids: list[str] | None = None) -> str:
    return json.dumps({"score": score, "confidence": 0.6, "evidence_ids": row["evidence_ids"][:1] if ids is None else ids, "reason": "r"})


def output(text: str, latency: float = 1.0, cost: float = 0.0, model: str = "m", error: str = "") -> dict[str, Any]:
    return {"text": text, "latency_s": latency, "cost_usd": cost, "model": model, "error": error}


@pytest.fixture
def four(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    picked = rows[:4]
    for row, score in zip(picked, (3, 1, 5, 2), strict=True):
        row["label"]["score"] = score
        row.update(checked=True, checked_by="reviewer-a")
    return picked


def test_score_model_fills_the_table_row(four: list[dict[str, Any]]) -> None:
    outputs = [
        output(answer(four[0], 4), latency=1.0, cost=0.001),
        output(answer(four[1], 3, ["card_zzz#c0"]), latency=3.0, cost=0.003),
        output("not json", latency=2.0),
        output("", latency=0.0, error="timed out"),
    ]
    row = score_model(four, outputs)
    assert (row["n"], row["n_valid"], row["n_errors"]) == (4, 2, 1)
    assert row["mae"] == pytest.approx(1.5) and row["within_1"] == pytest.approx(0.5)
    assert row["valid_json_rate"] == pytest.approx(0.5)
    assert row["real_evidence_share"] == pytest.approx(0.5)  # one real id, one invented
    assert row["latency_s_mean"] == pytest.approx(2.0) and row["latency_s_median"] == pytest.approx(2.0)
    assert row["cost_usd_per_score"] == pytest.approx(0.004 / 3)  # the failed call is not a score


def test_pick_case_finds_where_the_fine_tuned_model_lost_the_most(four: list[dict[str, Any]]) -> None:
    outputs = {
        "base": [output(answer(row, score)) for row, score in zip(four, (3, 4, 5, 2), strict=True)],
        "finetuned": [output(answer(row, score)) for row, score in zip(four, (3, 1, 2, 3), strict=True)],
        "hosted": [output(answer(row, score)) for row, score in zip(four, (2, 1, 4, 0), strict=True)],
    }
    case = pick_case(four, outputs, Counter({(four[2]["dimension"], 5): 2}))
    assert case is not None and case["kind"] == "worse"
    assert case["row_id"] == four[2]["row_id"] and case["compared_with"] == "base" and case["gap_points"] == 3
    assert case["answers"]["finetuned"]["error_points"] == 3 and case["human"]["score"] == 5
    assert any("2 example(s)" in line for line in case["observations"])


def test_pick_case_reports_an_invalid_reply_and_a_clean_sweep(four: list[dict[str, Any]]) -> None:
    perfect = [output(answer(row, row["label"]["score"])) for row in four]
    wrong = [output(answer(row, (row["label"]["score"] + 2) % 6)) for row in four]
    assert pick_case(four, {"base": wrong, "finetuned": perfect}, Counter()) is None
    assert pick_case(four, {"finetuned": perfect}, Counter()) is None  # nothing to compare with
    broken = [output("I think this idea is great") if index == 1 else item for index, item in enumerate(perfect)]
    case = pick_case(four, {"base": perfect, "finetuned": broken}, Counter())
    assert case is not None and case["row_id"] == four[1]["row_id"] and case["gap_points"] is None
    assert "not valid JSON" in case["observations"][0]


def test_report_has_the_required_columns_and_the_failure_case(four: list[dict[str, Any]]) -> None:
    outputs = {
        "base": [output(answer(row, 3), model="org/base") for row in four],
        "finetuned": [output(answer(row, 0), model="org/base + adapter") for row in four],
        "hosted": [output(answer(row, row["label"]["score"]), cost=0.0002, model="vendor/model") for row in four],
    }
    report = build_report(four, outputs, Counter(), ["a note"])
    text = render_markdown(report)
    assert "| Model | Rows | MAE | Within 1 point | Valid JSON | Real evidence ids | Latency per score | Cost per score |" in text
    assert "Fine-tuned model (LoRA): `org/base + adapter`" in text and "$0.000200" in text
    assert "## A case where fine-tuning did not help" in text and "did worse than" in text
    assert report["provisional"] is False and PROVISIONAL not in text
    assert report["test_set"] == {"rows": 4, "checked_rows": 4, "ideas": len({row["idea_id"] for row in four}),
                                  "checked_by": ["reviewer-a"], "corrected_rows": 0}
    json.dumps(report)  # the report is plain JSON


def test_run_model_uses_the_cache_and_only_builds_the_model_when_needed(tmp_path: Path, four: list[dict[str, Any]]) -> None:
    built = []

    def make() -> Any:
        built.append(1)
        return lambda row: Prediction(text=answer(row, 2), latency_s=0.5, model="m")

    cache = tmp_path / "cache" / "base.jsonl"
    first = run_model("base", four[:2], cache, make)
    assert len(first) == 2 and len(built) == 1
    second = run_model("base", four, cache, make)
    assert [item["row_id"] for item in second] == [row["row_id"] for row in four] and len(read_jsonl(cache)) == 4
    run_model("base", four, cache, make)
    assert len(built) == 2  # the third run found every reply in the cache
    run_model("base", four, cache, make, fresh=True)
    assert len(built) == 3 and len(read_jsonl(cache)) == 4


# --------------------------------------------------------------------------- hand-checked rows only


def prepare(data: Path, rows: list[dict[str, Any]], checked: int) -> list[dict[str, Any]]:
    """A dataset with 72 reserved rows, `checked` of them hand-checked after the split was written."""
    chosen, _ = reserve(rows, 72, 13, {})
    split = split_rows(rows, Labelled(), seed=13, val_fraction=0.1)
    write_split(split, data, 13, leak_check(split, Labelled()))
    apply_sheet(rows, [{"row_id": row["row_id"], "reviewer": "reviewer-a"} for row in chosen[:checked]])
    write_jsonl(data / "all.jsonl", rows)
    return chosen


def test_test_rows_are_the_reserved_rows_and_only_checked_ones_are_scored(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    chosen = prepare(tmp_path, rows, checked=65)
    test_rows, train_cells = load_test_rows(tmp_path)
    assert [row["row_id"] for row in test_rows] == [row["row_id"] for row in chosen]
    assert sum(train_cells.values()) == len(read_jsonl(tmp_path / "train.jsonl"))
    scored, provisional = choose_rows(test_rows, 60)
    assert not provisional and len(scored) == 65 and all(row["checked"] for row in scored)
    scored, provisional = choose_rows(test_rows, 60, allow_unchecked=True)
    assert not provisional and len(scored) == 65  # enough checked rows: the flag changes nothing


def test_evaluate_refuses_with_fewer_than_60_checked_rows(tmp_path: Path, rows: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]) -> None:
    prepare(tmp_path / "data", rows, checked=59)
    with pytest.raises(PipelineError, match="only 59 of the 72 test rows are hand-checked"):
        choose_rows(load_test_rows(tmp_path / "data")[0], 60)
    code = evaluate.main(["--data-dir", str(tmp_path / "data"), "--output-dir", str(tmp_path / "output"), "--skip-hosted"])
    assert code == 2
    error = capsys.readouterr().err
    assert "only 59 of the 72 test rows are hand-checked" in error and "--allow-unchecked" in error
    assert not (tmp_path / "output").exists()  # it stopped before loading any model


def _serve_scores(score: int) -> Any:
    def reply(request: httpx.Request) -> httpx.Response:
        allowed = json.loads(request.content)["response_format"]["json_schema"]["schema"]["properties"]["evidence_ids"]["items"]["enum"]
        content = json.dumps({"score": score, "confidence": 0.5, "evidence_ids": allowed[:1], "reason": "r"})
        return httpx.Response(200, json={"model": "scorer", "choices": [{"message": {"content": content}}]})

    return reply


@respx.mock
def test_allow_unchecked_writes_a_table_marked_provisional(
    tmp_path: Path, rows: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prepare(tmp_path / "data", rows, checked=10)
    monkeypatch.setattr(evaluate, "RESULTS_DIR", tmp_path / "results")
    respx.post("http://model.test/v1/chat/completions").mock(side_effect=_serve_scores(3))
    code = evaluate.main([
        "--data-dir", str(tmp_path / "data"), "--output-dir", str(tmp_path / "output"), "--allow-unchecked",
        "--skip-base", "--skip-finetuned", "--skip-hosted", "--server-url", "http://model.test",
    ])
    assert code == 0
    text = (tmp_path / "output" / "comparison.md").read_text(encoding="utf-8")
    assert text.splitlines()[2] == f"> **{PROVISIONAL}**" and PROVISIONAL == "PROVISIONAL: labels not hand-checked"
    report = json.loads((tmp_path / "output" / "comparison.json").read_text(encoding="utf-8"))
    assert report["provisional"] is True and report["label_status"] == PROVISIONAL
    assert report["test_set"]["rows"] == 72 and report["test_set"]["checked_rows"] == 10
    assert report["models"]["finetuned_gguf"]["valid_json_rate"] == 1.0
    assert PROVISIONAL in capsys.readouterr().out
    assert not (tmp_path / "results").exists()  # a provisional table is not copied to the tracked directory


@respx.mock
def test_with_enough_checked_rows_the_table_is_final(tmp_path: Path, rows: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    prepare(tmp_path / "data", rows, checked=60)
    monkeypatch.setattr(evaluate, "RESULTS_DIR", tmp_path / "results")
    respx.post("http://model.test/v1/chat/completions").mock(side_effect=_serve_scores(2))
    code = evaluate.main([
        "--data-dir", str(tmp_path / "data"), "--output-dir", str(tmp_path / "output"),
        "--skip-base", "--skip-finetuned", "--skip-hosted", "--server-url", "http://model.test",
    ])
    assert code == 0
    report = json.loads((tmp_path / "results" / "comparison.json").read_text(encoding="utf-8"))
    assert report["provisional"] is False and report["test_set"]["rows"] == 60 and report["test_set"]["checked_rows"] == 60
    assert PROVISIONAL not in (tmp_path / "results" / "comparison.md").read_text(encoding="utf-8")
