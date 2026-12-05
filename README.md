# Idea Validator

A student saves a profile, asks for project ideas or submits their own, and gets a verdict card:
**GO**, **PIVOT**, **NO-GO** or **INSUFFICIENT EVIDENCE**, with the evidence behind every score.

Agents gather and score evidence. A rule-based engine, not a model, decides the verdict.

## How it fits together

| Module | Directory | What it does |
|---|---|---|
| M1 | `services/ui`, `services/gateway` | Web interface and the only public API (login, rate limits, live progress) |
| M2 | `services/profile` | Users, profiles, ideas, versions, runs (Postgres) and caches (Redis) |
| M3 | `services/orchestrator` | Discover and Validate workflows as state machines |
| M4 | `services/scouts` | Collects product launches and complaints from public APIs |
| M5 | `services/tools` | The only exit to the internet: fetch, hosted-model proxy, budgets, sanitiser |
| M6 | `services/kb`, `jobs/ingestion` | Idea cards, hybrid search with reranking, ingestion |
| M7 | `services/analyst` | Niches, trends and gaps |
| M8 | `services/ideation` | Ideator, Gap Analyst and Skeptic |
| M9 | `services/validators` | Four scorers producing six dimension scores |
| M10 | `services/scorer`, `services/model-server`, `jobs/finetune` | Fine-tuned rubric scorer and its training pipeline |
| M11 | `services/verdict` | Rule-based Verdict Engine |
| M12 | `services/critic` | Evidence checks and guardrails |
| M13 | `services/agentops`, `jobs/evaluation` | Traces, registry, drift reports, dashboard, evaluation |
| M14 | `k8s/`, `Jenkinsfile`, `.github/` | Kubernetes manifests, CI and delivery |

The contract between modules is [docs/architecture.md](docs/architecture.md). Design decisions are in
[docs/decisions/](docs/decisions/). Research notes with sources are in [docs/research/](docs/research/).

## Run the tests

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check .
```

## Run the system

Copy `.env.example` to `.env` and fill it in. `.env` is never committed.

```
scripts/cluster_up.sh            # local k3d cluster and registry
scripts/create_secrets.sh        # Kubernetes Secret from .env
scripts/build_images.sh <tag>
scripts/push_images.sh <tag>
scripts/deploy.sh <tag>
scripts/smoke_test.sh
```

## The long run: data and fine-tuning

Collecting the data and fine-tuning the scoring model take hours, so they are **never started
automatically**. The project owner starts one script by hand and leaves the laptop on:

```powershell
# Checks only: the key, the cluster, Python, the GPU, llama.cpp, disk space. Starts nothing long.
powershell -ExecutionPolicy Bypass -File scripts\overnight.ps1 -DryRun

# The run itself.
powershell -ExecutionPolicy Bypass -File scripts\overnight.ps1
```

| Step | What runs | Where |
|---|---|---|
| collect | `scripts/collect_data.sh`: the scouts (Hacker News, GitHub, YC), ingestion, then the snapshot `data/kb/cards.jsonl.gz` | k3d cluster in WSL |
| fine-tune | `jobs/finetune/run_all.ps1`: label drafts (cost-capped), reserve the rows for hand-checking, split, train, merge, GGUF | laptop GPU |

Between the two steps the script stops the cluster (its data is kept), because the cluster and
the fine-tuning do not fit into 16 GB of memory together. Start it again afterwards with
`wsl bash scripts/cluster_up.sh`, or pass `-KeepCluster` on a machine with more memory.

It continues where it stopped when started again, and writes `logs/overnight-<time>.log`.
The model comparison is not part of it: it needs the hand-checked labels first
([jobs/finetune/README.md](jobs/finetune/README.md)).

## After the hand work

Two things only people can do: check at least 60 of the drafted training labels
(`jobs/finetune/review/review_sheet.csv`, see [jobs/finetune/README.md](jobs/finetune/README.md))
and label the 40 evaluation ideas, two people independently
(`eval/labelled/sheets/`, see [eval/labelled/README.md](eval/labelled/README.md)). Then one
script turns them into results: the model comparison, the verdict evaluation against the running
system, the threshold tuning and the report.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\after_labels.ps1
```

It stops with a message when a sheet is not ready, and `-From <step>` starts again later on.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes reach `main` only through pull requests with one approving review and green checks. GitHub enforces this as branch protection only on a public repository (or a paid plan), so while the repository is private the rule is kept by hand and merges go through a script that refuses a pull request with a check that is not green.
Every use of an AI tool is recorded in [docs/ai-usage-log.md](docs/ai-usage-log.md).
