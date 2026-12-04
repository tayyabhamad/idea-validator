# Idea Generator with Go / No-Go · Research report

Date: 2026-12-04. Status: research only, nothing has been built.

This is the summary. The detail, with a source link beside every claim, is in five notes:

| Note | Covers |
|---|---|
| [00-requirements.md](research/00-requirements.md) | The brief as a checklist, the verdict maths checked by hand, ambiguities, human-only tasks |
| [01-fine-tuning.md](research/01-fine-tuning.md) | PyTorch on the RTX 5060, base model, training recipe, GGUF, serving |
| [02-data-sources.md](research/02-data-sources.md) | Each source's API, limits and terms, and how many cards it can supply |
| [03-rag-agents.md](research/03-rag-agents.md) | Vector store, embeddings, OpenRouter, orchestrator, live progress, metrics, injection defence |
| [04-platform.md](research/04-platform.md) | Local cluster, NetworkPolicy, ingress, Jenkins, registry, GitHub Actions, branch protection |

How to read the confidence column: **checked** means I or an agent confirmed it against a live primary source today,
**documented** means it is what the official docs say but nobody has run it on this laptop, **estimate** means a
reasoned guess that the first run must replace.

## 1. Decisions

| Area | Choice | Why | Confidence |
|---|---|---|---|
| Services | Python 3.12, FastAPI 0.165, Pydantic 2.14, one image per module (14 images) | Matches the guide's Dockerfile pattern and repository layout | checked (versions) |
| UI | React + Vite + TypeScript, Vitest for component tests, nginx with the API address injected at start-up | "API address set at runtime", "component tests" | documented |
| Orchestrator (M3) | Hand-written asyncio state machine with a pure transition function and a `run_steps` table holding an input hash per step | Easiest to unit-test with recorded responses and to explain in a viva. The input hash gives "re-run only what changed" | documented |
| Vector store (M6) | Qdrant 1.20, dense + sparse BM25 fused with RRF, then a cross-encoder rerank | Built-in hybrid search. Matches the separate "vector store (PVC)" in the brief. pgvector has no built-in hybrid | checked (versions) |
| Embeddings | `fastembed` 0.9.1 on ONNX Runtime: `bge-small-en-v1.5`, `Qdrant/bm25`, reranker `ms-marco-MiniLM-L-6-v2` | Runs on CPU with no PyTorch in the image | checked (versions), estimate (speed) |
| Retrieval gate | Recall@10 at card level on 20+ hand-written queries, pytest fails below baseline minus 0.05 | One query is worth 0.05, so the gate needs that tolerance | documented |
| Hosted model | OpenRouter. Agents: `anthropic/claude-haiku-5.5` or `openai/gpt-6-luna` ($0.10 / $0.50 per million tokens). Bulk labelling: `deepseek/deepseek-v4.1-flash-1017` ($0.02 / $0.20) | Cheap, all support structured output and tools | checked (prices), not tested (quality) |
| Fine-tuned model (M10) | `Qwen/Qwen2.5-1.5B-Instruct`, plain bf16 LoRA (no 4-bit needed), TRL 1.19 + PEFT 0.22, on this laptop | Apache-2.0, not gated, no thinking mode, 1.54B parameters is inside the 1B to 3B rule | checked (model card, versions, GPU works with PyTorch), estimate (VRAM, time) |
| Model serving | llama.cpp server, Q4_K_M GGUF (about 1.1 GB), CPU only, JSON-schema constrained output, behind a thin `/score` wrapper | Much lighter than Ollama (3.5 GB image, unloads the model when idle) | documented |
| Live progress | Server-Sent Events from FastAPI, Redis Streams between orchestrator and gateway | Streams let a browser that joins late replay earlier events | documented |
| AgenticOps (M13) | JSON-lines traces plus a Postgres index, `prometheus-client`, Prometheus 3.16 and Grafana 13.3 provisioned from files | Matches Guide section 7 | documented |
| Cluster | **k3d** (k3s 1.35) instead of minikube | NetworkPolicy enforcement, Traefik ingress, metrics-server and storage are all built in, and it is the lightest option | documented, not run here |
| Ingress | Traefik bundled with k3s | ingress-nginx was archived on 24 Mar 2026 | checked |
| Registry | k3d's local registry, images tagged by commit SHA | No token, fast, still a real "push to registry" | documented |
| CI | GitHub Actions: ruff, mypy, pytest, Vitest, retrieval gate, matrix Docker build, Trivy, kubeconform, one aggregate required check | Guide section 8.1 | checked (action versions) |
| Delivery | Jenkins LTS in a container with Docker CLI and kubectl, SCM polling, nightly timer for the evaluation Job | Guide section 8.2 | documented, not run here |

## 2. What changed from my first proposal, and why

| First proposal | Now | Reason |
|---|---|---|
| minikube with Calico | k3d | Same result with less memory and no extra network plugin. minikube's ingress addon still installs the archived ingress-nginx |
| GHCR | Local k3d registry | No token to manage. GHCR packages start private and need a pull secret |
| YC directory as a main source | YC is optional | No official API. Details in section 4 |
| PyTorch `cu128` | `cu130`, PyTorch 2.14.1 | The build I ran on this GPU. 2.15.0 with `cu132` is newer but untested here |
| WSL at 8 GB | WSL at 10 GB | The idle estimate is 4.7 to 8.4 GB, which leaves no room for builds and rollouts at 8 GB |

## 3. Findings that shape the design

1. **Every hosted-model call must go through M5.** The NetworkPolicy lets only the tool layer reach the internet, so agents and the scorer fallback cannot call OpenRouter directly. M5 gets an LLM proxy route. That also makes it the single place where tokens, cost and budgets are counted.
2. **CronJobs and Jobs are blocked from the internet too.** Scouts fetch only through M5. The model file cannot be downloaded by the model-server pod, so it is shipped as an image layer in the local registry or copied onto a volume by the import Job.
3. **Four scorers, six scores.** The brief names four scorers but six dimensions. Competition and Differentiation returns two scores, and the Feasibility scorer also returns Learning. This becomes a design decision record.
4. **The verdict maths in the brief is correct.** I recomputed the worked example: 70.5, 69.87 after the weight change, 73.5 and 73.07 after the what-if. The 14 sensitivity runs in the guide's JSON match 6 weights x 2 directions + 2. These become unit tests.
5. **`stability` is a separate field.** The four verdicts stay as they are, and STABLE or BORDERLINE is reported beside them, as in the guide's JSON.
6. **Two traps in the training library.** A model passed by name loads in float32 unless told otherwise, and the default `max_length` of 1024 cuts off the end of each example, which is the JSON answer the model is meant to learn.
7. **llama.cpp has `/health` but no `/ready`,** and its prompt cache defaults to 8 GB of RAM. The wrapper provides `/ready`, and the server runs with `--cache-ram 0`.
8. **JSON-schema output guarantees syntax only.** The 0 to 1 range for confidence, real evidence ids and truncated output still need checks in code, which is where "retry once, then fall back" goes.
9. **OpenRouter can return an error inside an HTTP 200 response,** and a fallback model that lacks structured output gives a 503. Both need handling and a behaviour test.
10. **The Trivy GitHub Action was hijacked on 19 Mar 2026.** Actions are pinned by commit SHA, not by tag.
11. **Qdrant warns about data loss on folders mounted from Windows.** Its volume stays on the cluster node's own filesystem.
12. **Protected main means every merge needs a teammate's approval.** The repository owner cannot approve their own pull request, so Hamza or Zain has to click approve on each one. That sets the pace of merging.

## 4. Data plan

| Source | Status | Planned cards | Notes |
|---|---|---|---|
| Hacker News (Algolia search + official Firebase API) | clean | about 1,000 | 14,171 Show HN posts with 5+ points in the last 24 months. Comment search supplies complaint evidence |
| GitHub REST search | clean | 600 to 700 | 68,431 repositories with 100+ stars created in the window. Issue search supplies "missing feature" evidence |
| Product Hunt API v2 | clean, needs a free account token | a few hundred | Non-commercial use only, which fits a course project |
| YC directory | **terms problem** | up to 1,470 | See below |
| Reddit | avoid | 0 | Its API terms forbid using content to train models, and robots.txt disallows everything |

Hacker News and GitHub alone give about 1,650 cards across all 24 months, so the 1,500 minimum does not depend on YC.
What is missing is a clean **third** platform, and the evidence gate itself needs at least two platforms per idea.

**The YC problem.** YC has no official API, its robots.txt disallows `/companies?*`, and its terms forbid scraping.
The `yc-oss` JSON mirror never touches ycombinator.com from our side, but it has no licence and is itself built from
YC's internal search index. The brief names "YC directory" as a suggested source, so the instructor expects it, but
the brief also says "official APIs or pages that allow it". My recommendation: make Product Hunt the third counted
source, and add YC from the mirror as a fourth with the disclosure paragraph drafted in note 02, kept out of the
fine-tuning data. If you would rather not make a Product Hunt account, ask the instructor whether the mirror is acceptable.

No source gives funding amounts, so `funding_usd` on a card will usually be empty.

## 5. Model plan and cost

| Use | Model | Where it runs |
|---|---|---|
| Ideator, Gap Analyst, Skeptic, Critic, clarifying questions | Hosted, via M5 | OpenRouter |
| Four scorers | Fine-tuned Qwen2.5-1.5B | Own container on CPU, falls back to hosted |
| Drafting 300 to 600 training labels | Hosted bulk model | OpenRouter |
| Verdict | No model | M11, plain code |

Cost estimates, all mine and all rough: one Validate run about half a cent, one Discover run 2 to 3 cents, drafting
600 labels about 5 cents, the whole project a few dollars. Your key is valid, has no spend cap, and expires on
3 Jan 2027. I could not see the account's credit balance.

A 10-example comparison at build time picks between Haiku 5.5 and GPT-6 Luna. I have not tested either on this task.

## 6. This laptop

| Item | Found | Enough? |
|---|---|---|
| GPU | RTX 5060 Laptop, 8 GB VRAM, driver 621.24 | Yes on paper. Training estimate 4.5 to 6.5 GB VRAM and 5 to 20 minutes |
| RAM | 15.7 GB | Tight. WSL needs 10 GB for the cluster, leaving about 6 GB for Windows |
| CPU | i7-14700HX, 28 threads | Yes |
| Disk | C: 106 GB free, E: 55 GB free | Yes |
| Installed | Python 3.12.10, Node 24, git, `gh` (logged in). In WSL: Docker, kubectl, minikube 1.37 | k3d and the training libraries still need installing |
| GPU test with PyTorch | PyTorch 2.14.1 `cu130` in a throwaway environment: CUDA available, the card's `sm_120` architecture is in the build, 7.0 of 8.1 GB VRAM free | Yes, the card works. The test's raw speed (20 large bf16 multiplications in 22.6 s, warm-up included) is not a training benchmark |

Training and the cluster should not run at the same time.

## 7. Team and repository

Three members, GitHub handles `tayyabhamad`, `HamzaMahfooz12` and `szainali18-eng`. Names and roll numbers
appear only in the submitted report, not in the repository. The repository has to be public
for free branch protection with required checks (a private one needs GitHub Pro), so no key may ever be committed.
No GitHub token is needed from you: `gh` is already logged in with `repo` and `workflow` scopes.

## 8. Build order

The guide's last warning is to get a thin version running on Kubernetes early, so the order is:

| Phase | What | Proves |
|---|---|---|
| 0 | Three quick checks: NetworkPolicy with two dummy pods on k3d, an SSE stream through Traefik for over 60 seconds, Jenkins running `kubectl get nodes` | The risky platform pieces work on this laptop |
| 1 | Repository, protected main, schemas, verdict engine with full unit tests, CI skeleton | The part with the clearest marks is done and tested first |
| 2 | Thin slice on Kubernetes: UI, gateway, profile, orchestrator, tool layer, knowledge base with a small snapshot, hosted scorer, verdict | One Validate run produces a real verdict card |
| 3 | Scouts, ingestion to 1,500+ cards, niches and trends, retrieval gate | M4, M5, M6, M6i, M7 |
| 4 | Discover debate, critic, challenge, what-if, approval gate, clarifying questions | M8, M9, M12 and U2 to U10 |
| 5 | Dataset, label review, training, GGUF, scorer container, comparison table | M10, M10t |
| 6 | Traces, replay, budgets, evaluation harness, drift report, dashboard | M13 |
| 7 | Jenkins delivery, autoscaler, measured requests and limits, rollout and rollback | M14 |
| 8 | Verdict tuning on the labelled set, report, screenshots, decision records, logs | Submission |

## 9. What I need from you

1. **Group size.** The brief says groups of 2 and you are three. This needs the instructor's answer.
2. **Third source.** A free Product Hunt account and API token, or the instructor's word that the YC mirror is acceptable.
3. **Deadline.** It decides how much of phases 5 to 8 gets polish.
4. **Go-ahead for two machine changes:** raise the WSL memory cap from 8 GB to 10 GB, and install k3d inside WSL.
5. **Teammates on call for approvals.** Each pull request needs one of them to approve it.
6. **Later:** hand-check 60 labels, label about 40 ideas for verdict tuning, sign the contribution table.

## 10. Not yet verified

- Nothing in the platform note was run. NetworkPolicy enforcement on k3d inside WSL, the Jenkins-to-cluster path and SSE through Traefik are documented behaviour only. Phase 0 exists to test them.
- All memory, VRAM, training-time and CPU-speed figures are estimates. The GPU test proved PyTorch can use the card, not how fast training will be.
- Whether a 1.5B model scores well enough against the rubrics is unknown until the comparison table exists. The fallback is the runner-up `Qwen3-1.7B` or a 3B model with QLoRA.
- Kaggle's current free limits could not be read.
- Reddit's free-tier rate numbers could not be read. It is excluded anyway.
- Each note ends with its own full list of unverified items (about 60 in total).
