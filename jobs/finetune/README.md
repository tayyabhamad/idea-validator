# Fine-tuning pipeline (M10t)

Builds the dataset for the scoring model, trains a LoRA adapter on `Qwen/Qwen2.5-1.5B-Instruct`,
exports it as a GGUF file for `model-server`, and compares it with the base model and the hosted
model. It runs **offline on the laptop GPU** (Windows 11, 8 GB VRAM, Python 3.12), outside the
cluster. Settings are in `config.yaml`.

## Long jobs are started by hand

**Dataset building, training and export are started by the project owner, by hand.** Nothing in
this repository starts them: no hook, no CI step, no Jenkins stage, no other script calls
`run_all.ps1`, `train.py`, `build_dataset.py` or `export.py`. The tests never load a model, use a
GPU or the network.

The intended use is one unattended run before leaving the machine overnight, **before** any label
has been hand-checked. That is safe because `review export` reserves the rows that will be
hand-checked first, and `split` keeps every reserved idea out of training.

| Step | Command | Started by | Expected duration (estimates, not measured) |
|---|---|---|---|
| Setup | (inside `run_all.ps1`) | owner | 10 to 25 min once, about 3 GB of downloads |
| Build dataset | `python -m iv_finetune.build_dataset` | owner, **costs money** | 40 to 90 min, up to about 1,440 hosted calls, stops at the cost cap |
| Reserve review rows | `python -m iv_finetune.review export` | owner | under 1 min |
| Split | `python -m iv_finetune.split` | owner | under 1 min |
| Train | `python -m iv_finetune.train` | owner | 10 to 40 min on an 8 GB GPU, plus about 3 GB of model download the first time |
| Export | `python -m iv_finetune.export` | owner | 5 to 10 min merge, 5 to 10 min more for GGUF conversion and quantisation |
| Hand-check | fill the sheet, `python -m iv_finetune.review import` | two people | 2 to 3 hours of reading for 72 rows |
| Evaluate | `python -m iv_finetune.evaluate` | owner, after hand-checking | 15 to 30 min, about 70 hosted calls |

## The overnight run

From the repository root, in PowerShell:

```powershell
# What would run, and for how long. Installs, writes and runs nothing.
powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1 -DryRun

# First night: there is no dataset yet, so building it must be allowed and capped.
$env:OPENROUTER_API_KEY = "<key>"      # this shell only; it is never read from a file or logged
powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1 -BuildDataset -CostCapUsd 0.50 -Snapshot <cards.jsonl.gz>

# Any later night (the dataset exists): reserve, split, train, export.
powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1
```

`run_all.ps1` prints the plan with a rough duration per step, then runs unattended:

1. **setup** creates `jobs\finetune\.venv` (its own environment, not the repository's `.venv`),
   installs `torch==2.14.1` from `https://download.pytorch.org/whl/cu130` and then
   `requirements-train.txt`.
2. **build dataset** only when `data\all.jsonl` is missing **and** `-BuildDataset` is given. It
   needs `-CostCapUsd`, `-Snapshot` (or `-KbUrl`) and `OPENROUTER_API_KEY`. Without `-BuildDataset`
   and without a dataset the script stops before doing anything.
3. **review export** when `data\review_selection.json` is missing.
4. **split**, **train**, **export**.

Evaluation is **not** part of this run. Start it with `-Evaluate` after the hand-checking.

- Everything is logged to `jobs\finetune\logs\run_all-<timestamp>.log`.
- It stops at the first step that fails and exits with that step's exit code.
- It is resumable: a step whose outputs exist is skipped. `-Force` runs split, train, export and
  evaluate again; it never rebuilds an existing dataset and never changes the review selection.
  After a failed `-Force` run, start again with `-Force`.
- It asks Windows not to sleep while it runs. Keep the laptop on mains power.
- `-LlamaCppDir <folder>` (or `LLAMA_CPP_DIR`) makes the export step also run the two GGUF commands.
  `scripts\setup_llama_cpp.ps1` puts a pinned llama.cpp release into `tools\llama.cpp`.
- `-SetupOnly` installs the environment and stops (no dataset, model or key needed).
- `scripts\overnight.ps1` in the repository root runs the data collection on the cluster and then
  this script, as one unattended run.

## The steps, one by one

Run from the repository root with the environment that has the training libraries
(`jobs\finetune\.venv\Scripts\python.exe` after setup). Set `$env:PYTHONPATH = "jobs\finetune\src"`.

```powershell
# By hand, instead of the setup step:
#   py -3.12 -m venv jobs\finetune\.venv
#   jobs\finetune\.venv\Scripts\python.exe -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
#   jobs\finetune\.venv\Scripts\python.exe -m pip install -r jobs\finetune\requirements-train.txt

# 1. Dataset: data\all.jsonl (360 rows, 10 per dimension and score level). Calls the hosted model.
python -m iv_finetune.build_dataset --snapshot <cards.jsonl.gz> --max-cost-usd 0.50
#    --dry-run forms the ideas and prompts without calling a model; a stopped run continues from data\drafts.jsonl.

# 2. Reserve the rows for hand-checking: marks them review_selected in data\all.jsonl, writes
#    data\review_selection.json and review\review_sheet.csv (+ .md). About 72 rows, whole ideas only.
python -m iv_finetune.review export

# 3. Split by idea: data\train.jsonl, val.jsonl, test.jsonl, split.json.
python -m iv_finetune.split

# 4. Train the adapter: output\run-<timestamp>\adapter, settings and loss curve in results\settings.json.
python -m iv_finetune.train

# 5. Merge and write the GGUF commands (run them when llama.cpp is found).
python -m iv_finetune.export --llama-cpp-dir <llama.cpp folder>

# 6. After hand-checking: apply the sheet, then compare the models.
python -m iv_finetune.review import --sheet jobs\finetune\review\review_sheet.csv
python -m iv_finetune.evaluate
```

The dataset builder runs outside the cluster, so it calls OpenRouter directly instead of going
through the tool layer. The key comes from `OPENROUTER_API_KEY` in the environment only.

## What keeps the test set honest

- `review export` picks whole ideas, covering every dimension and score level as evenly as the
  drafts allow, and **records the pick before training**: `review_selected: true` on the rows and
  the row ids and idea ids in `data\review_selection.json`. A second export writes the same
  selection again (`--reselect` picks afresh; then split and train again).
- `split` puts every idea that has a `review_selected` **or** `checked` row into the test set, and
  never puts one idea (by id or by text) into two sets. It refuses to write a split with fewer than
  60 reserved rows.
- Ideas listed in `eval\labelled\ideas.jsonl` (the verdict labelled set) are excluded from every
  set, by id and by text.
- `evaluate` scores against rows with `checked: true` only. With fewer than 60 of them it stops
  with a message. `--allow-unchecked` scores all reserved rows instead and writes the table with
  the line **PROVISIONAL: labels not hand-checked**; such a table stays in `output\` and is not
  copied to `results\`. Do not report it.

## Hand-checking

Open `review\review_sheet.csv` in Excel or LibreOffice (`review_sheet.md` is the same content,
easier to read). For every row: read the idea, the evidence and the draft score.

- Draft is right: write your reviewer id in `reviewer`, leave the `corrected_*` cells empty.
- Draft is wrong: also fill `corrected_score` (0 to 5), and `corrected_reason` or
  `corrected_evidence_ids` if they need changing.

Use reviewer ids (`R1`, `R2`), not names. `review import` applies the corrections and marks the
rows `checked: true`. A row with corrections but no reviewer is refused; a row with neither stays
unchecked. At least 60 checked rows are needed for the comparison.

## Comparison table

`python -m iv_finetune.evaluate` (or `run_all.ps1 -Evaluate`) runs the base model, the fine-tuned
model and the hosted model (the scorer's fallback tier in `config\models.yaml`) on the checked test
rows, with exactly the prompt the scorer service sends. It writes `output\comparison.md` and
`.json` and copies them to `results\`: mean absolute error, share within one point, valid-JSON
rate, share of cited evidence ids that exist, latency and cost per score, and one case where
fine-tuning did not help. `--skip-hosted` needs no key and pays nothing. `--server-url <url>` adds
the GGUF served by a running llama.cpp server. Replies are cached in `output\eval-cache\`.

## GGUF and where the weights are published

`export` writes `output\run-<timestamp>\gguf_commands.ps1` with the two llama.cpp commands
(`convert_hf_to_gguf.py --outtype bf16`, then `llama-quantize ... Q4_K_M`). The result is
`output\run-<timestamp>\scorer-Q4_K_M.gguf` (about 1.1 GB).

**Weights are not in git** (`output\`, `*.gguf`, `*.safetensors` are ignored). They are published:

1. **Hugging Face Hub model repository** (primary): the adapter folder and the Q4_K_M GGUF.

   ```
   hf auth login
   hf repos create <name>
   hf upload <user>/<name> jobs\finetune\output\run-<timestamp>\adapter adapter
   hf upload <user>/<name> jobs\finetune\output\run-<timestamp>\scorer-Q4_K_M.gguf scorer-Q4_K_M.gguf
   ```

2. **GitHub release asset** (mirror): the same GGUF file, which is under the 2 GiB asset limit.

Keep the Apache-2.0 licence and the attribution to the base model in the model card. Write the
repository URL and the file's sha256 into the project README when it is published.

The cluster gets the file with `bash scripts/import_model.sh <path>\scorer-Q4_K_M.gguf`.

## What is tracked

| Path | In git | Content |
|---|---|---|
| `data\` | yes | `all.jsonl`, `drafts.jsonl`, `review_selection.json`, the split files |
| `review\` | yes | the review sheet, before and after filling |
| `results\` | yes | `settings.json` (hyperparameters, loss curve) and the final comparison table |
| `output\`, `logs\`, `.venv\` | no | adapters, merged weights, GGUF files, caches, logs |

## Tests

`pytest jobs/finetune` from the repository root. No network, no GPU, no model; the heavy libraries
are imported only inside the functions that need them and are not installed in the repository's
`.venv`.
