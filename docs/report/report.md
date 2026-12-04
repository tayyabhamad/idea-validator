<div class="cover" markdown="1">

# Idea Generator with Go / No-Go

<div class="sub">CS4032 Software Construction and Development · Semester project report · 6 December 2026</div>
<!-- team -->

</div>

## 1. Summary and changes from the given architecture

A student saves a profile (skills, hours, goal), asks for project ideas or submits one, and gets a
verdict card: **GO**, **PIVOT**, **NO-GO** or **INSUFFICIENT EVIDENCE**, with the evidence behind
every score. Agents collect and score evidence; a rule-based engine, not a model, decides the
verdict. All fourteen modules of the brief are built, each in its own image, and run on a local
Kubernetes cluster.

| What | Result |
|---|---|
| Knowledge base | 12,907 idea cards from 3 sources (Hacker News 6,714, GitHub 4,719, YC 1,474), 8,138 of them products |
| Retrieval | Recall@10 0.95, MRR@10 0.91 on 22 hand-written queries |
| Scoring model | Qwen2.5-1.5B-Instruct with a LoRA adapter, [[FT_ROWS]] examples, served on CPU as a [[GGUF_MB]] MB GGUF file |
| One Validate run | [[VALIDATE_SECONDS]] s, $[[VALIDATE_COST]], [[VALIDATE_TRACE]] trace records |
| One Discover run | [[DISCOVER_SECONDS]] s, $[[DISCOVER_COST]], [[DISCOVER_TRACE]] trace records |
| Tests | 1,050 Python tests, [[UI_TESTS]] interface tests, 9 end-to-end scenarios; 40 checks on every pull request |
| Images | 17 (15 services, 2 jobs), tagged with the commit SHA |

**What we changed from the architecture in the brief, and why.**

| Brief | Built | Reason |
|---|---|---|
| Only M5 reaches the internet, yet agents call a hosted model | Hosted-model calls also go through M5 (`POST tools/llm`) | The NetworkPolicy then holds with no exception, and M5 is the one place where tokens, cost and budgets are counted (decision record 0002) |
| Four scorers, six dimensions | Competition and Differentiation come from one scorer; the Feasibility scorer also returns Learning | Each pair reads the same evidence and the same profile fields |
| BORDERLINE drawn as an outcome of the GO branch | Four verdicts plus a separate `stability` field (STABLE or BORDERLINE), computed for every scored idea | Section 5.3 of the brief says any flipped run makes a card borderline; the guide's JSON has the same field |
| minikube | k3d (k3s in Docker) | NetworkPolicy enforcement, an ingress controller, metrics-server and storage are built in, and it needs the least memory on a 16 GB laptop (0003) |
| A hosted registry | The local k3d registry | No token to keep; it is still a real push and pull by commit SHA |
| An agent framework | A hand-written state machine: a pure `next_state` function and one handler per state | Every transition is unit-tested, and an input hash per step lets a what-if re-run only what changed (0004) |
| Prometheus and Grafana | One dashboard page served by the AgenticOps service, plus `/metrics` | Fits the memory of the laptop; the numbers come from the same trace ledger |
| YC directory as a source | A public JSON list of YC companies, read through M5 | YC has no API and its site forbids scraping; see the note in section 4 |

## 2. Modules and architecture

<figure>
<img src="img/architecture.svg" alt="Architecture: entry, control, agents and rules, data and tools, stores">
<figcaption>Figure 1. The modules and who calls whom. Only the tool layer (M5) may leave the cluster.</figcaption>
</figure>

| Module | Service | What it does |
|---|---|---|
| M1 | `ui`, `gateway` | React interface; the only public API: login, rate limits, live progress as server-sent events |
| M2 | `profile` | Users, profiles, ideas, versions, runs in Postgres (routes, services, repositories); caches in Redis |
| M3 | `orchestrator` | Discover, Validate, What-if and Challenge as state machines; waits for answers and approvals |
| M4 | `scouts` | Three CronJobs collect launches and complaints from Hacker News, GitHub and the YC list |
| M5 | `tools` | Fetch with an allow-list, cache, rate limits and a sanitiser; proxy to the hosted models; budget counters |
| M6 | `kb`, ingestion job | Idea cards, de-duplication, chunks, hybrid search (dense + BM25, fused) and a cross-encoder rerank |
| M7 | `analyst` | Groups cards into niches, computes trends and gaps |
| M8 | `ideation` | Ideator, Gap Analyst and Skeptic; at most three debate rounds |
| M9 | `validators` | Four scorers that return six dimension scores, each with evidence ids |
| M10 | `scorer`, `model-server` | The fine-tuned rubric scorer on CPU (llama.cpp), with the hosted model as fallback |
| M11 | `verdict` | The rule-based Verdict Engine: gates, weighted score, confidence, sensitivity, what-if |
| M12 | `critic` | Input rail, evidence check for every claim, the judge of the Skeptic's objections |
| M13 | `agentops`, evaluation job | Traces, run ledger, registry of prompts and rubrics, drift reports, dashboard, evaluation |
| M14 | `k8s/`, `Jenkinsfile`, `.github/` | Manifests, GitHub Actions checks, Jenkins delivery |

Rules that hold everywhere: only M11 decides; only M5 reaches the internet; no score or claim
without an evidence id from the same run; fetched text is data inside a delimited block, never an
instruction; every step, tool call and model call is traced under the run id; retries, debate
rounds, time and spend are bounded; cache keys carry the profile, rubric, weights and engine
versions; every request and response is a Pydantic model from one shared file.

## 3. Verdict design

**Gates, checked first.** A failed gate decides the verdict whatever the score.

| Gate | Passes when | If it fails |
|---|---|---|
| Evidence | 3 or more independent cards (distinct URLs) on 2 or more platforms | INSUFFICIENT EVIDENCE |
| Feasibility | Estimated build hours fit `hours_per_week x weeks x team_size` | NO-GO, with the gap in hours |
| Risk | No legal or safety blocker (rules in `config/risk_rules.yaml`) | NO-GO, naming the blocker |
| Duplicate | No product with the same core features for the same user, unless Differentiation is 3 or more | NO-GO, naming the product |

**Score.** `score = sum(weight x dimension score) / 5`, from 0 to 100. The weights depend on the
goal and add to 100:

| Goal | Demand | Compet. | Differ. | Feasib. | Risk | Learn. |
|---|---|---|---|---|---|---|
| Startup | 25 | 20 | 20 | 15 | 15 | 5 |
| Portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| Course project | 10 | 10 | 15 | 35 | 10 | 20 |

**Confidence** is `0.7 x mean dimension confidence + 0.3 x min(1, sources / 5)`; below 0.5 the
engine abstains with INSUFFICIENT EVIDENCE. **Thresholds:** GO needs a score of at least
`T_go` and no score under the floor on the first five dimensions; a score of at least `T_no`, or
a floor breach, gives PIVOT and names the weakest dimension; below `T_no` is NO-GO.
**Stability:** the engine repeats the decision 14 times (each of the six weights up and down by
20 percent with the difference shared among the others, and the least confident score up and
down by one point). If any run changes the verdict the card says BORDERLINE and shows what
flips it. **Challenge:** each objection of the Skeptic that the Critic finds backed by evidence
lowers the matching score by 0.5 (at most 1.0) and its confidence by 0.1, and the engine decides
again. **What-if:** the engine searches for the smallest change that changes the verdict;
applying it stores version 2 of the idea and re-runs only the steps whose inputs changed.

**Rubrics.** One versioned file per dimension (`rubrics/<dimension>@v1.yaml`) holds the question,
an anchor for every score from 0 to 5, one worked example per level, the features computed in
code, and the blend: `final = 0.6 x model judgment + 0.4 x feature score`, rounded to 0.5. The
model sees the anchors and the evidence and must return a score, a confidence, evidence ids and
one sentence. An answer that is not valid JSON, cites an id it was not given or leaves the range
is retried once and then replaced by the fallback; a scorer with nothing to cite abstains.

**Tuning.** [[TUNING_TEXT]]

[[CONFUSION_TABLES]]

**Worked example.** The example of the brief (Portfolio weights, scores 3.5, 2.0, 3.0, 4.0, 3.5,
4.5) is three unit tests of the engine: 352.5 / 5 = **70.5**, GO; with the Feasibility weight
moved from 25 to 20 the score is **69.87**, so the card says GO, BORDERLINE; raising Competition
to 3.0 gives **73.5** (73.07 under the same weight change), a stable GO. [[REAL_EXAMPLE]]

## 4. Knowledge base

**Sources.** Three scouts run as CronJobs and fetch only through the tool layer.

| Source | How | What it gives | Raw items | Cards |
|---|---|---|---|---|
| Hacker News | Algolia search API | Show HN and Launch HN posts (products); comments with complaint phrases | 6,860 | 6,714 |
| GitHub | REST search API | Repositories with 100 or more stars created in the window; feature-request issues | 4,810 | 4,719 |
| YC companies | Public JSON list (`yc-oss`) | Companies of the last batches, with one-line descriptions | 1,500 | 1,474 |

The window is the last 24 months (71 cards, 0.6 %, carry an older publication date and are kept). Ingestion cleans each item and writes an idea card (name,
summary, kind, tags, source links, dates). Items that point at the same product (same homepage
host or repository) are merged into one card, which is how a card gets sources on several
platforms. The text is split into chunks of 120 words with 20 words of overlap; a chunk keeps its
card id, so an evidence id is `<card id>#c<n>`. No model is called during ingestion. The job
fails when fewer than 1,500 product cards exist or the newest card is older than 14 days.

*Ethics note.* Hacker News and GitHub are read through their official APIs, inside their rate
limits. YC has no API and its site does not allow scraping, so nothing is fetched from
ycombinator.com: the scout reads a public JSON list of YC companies that other people maintain.
That list has no licence, which we state here; its cards are used for retrieval only and are kept
out of the fine-tuning data. No personal data is stored: the scouts never keep the author of a
post or the owner of a repository.

**Retrieval.** A query is embedded (`bge-small-en-v1.5`, 384 dimensions) and also turned into a
BM25 sparse vector; Qdrant returns 40 candidates per leg, fused with reciprocal rank fusion; the
best 30 go through a cross-encoder (`ms-marco-MiniLM-L-6-v2`) and at most two chunks per card stay.
All three models run on CPU with ONNX Runtime.

| Search stage | Recall@10 | MRR@10 |
|---|---|---|
| Dense only (bge-small) | 0.886 | 0.793 |
| BM25 only | 0.886 | 0.792 |
| Both, fused with RRF | **0.977** | 0.877 |
| Fused, then cross-encoder rerank (what the service runs) | 0.955 | **0.915** |

*22 hand-written queries on a frozen corpus of 600 real cards: the expected cards, up to eight
look-alike cards per query (same topic, kept on purpose as hard negatives) and a fixed random sample
of the rest. Query types: 6 keyword, 10 paraphrase (the product is described without its words,
for example "earbuds that tell me when I am slouching" for an AirPods posture coach), 2 complaint
and 4 filter (source, kind and date). Recall is counted at card level.* Fusion helps most: each leg
alone misses a different 11 %. The reranker puts the right card first more often (MRR +0.04) but
pushed one expected card out of the top 10, so it costs half a query of recall. The hardest query is q08: the posture coach is found, but at rank 8.

The gate in CI recomputes Recall@10 on a frozen copy of the corpus and fails a pull request that
lowers it by more than 0.05 (one query out of twenty).

## 5. Fine-tuning

**Data.** [[FT_DATA_TEXT]]

**Settings.** Base model `Qwen/Qwen2.5-1.5B-Instruct` (1.54 B parameters, Apache-2.0). LoRA on all
linear layers, r = 16, alpha = 32, dropout 0.05; bf16, no quantisation during training; learning
rate 2e-4 with a cosine schedule, batch 4 with 4 accumulation steps, [[FT_EPOCHS]] epochs, best
epoch by validation loss; loss on the assistant's answer only; maximum length 2,048 tokens so the
JSON answer at the end of an example is never cut off. Trained on the laptop's RTX 5060 (8 GB) in
[[FT_MINUTES]] minutes. The adapter is merged, converted to GGUF and quantised to Q4_K_M
([[GGUF_MB]] MB) with llama.cpp; the model server answers with a JSON schema enforced, on CPU.

**Comparison.** [[FT_COMPARISON_TEXT]]

[[FT_COMPARISON_TABLE]]

**One case where it did not help.** [[FT_FAILURE_CASE]]

## 6. AgenticOps results

Every agent step, tool call and model call writes one trace record (run id, step, parent step,
agent, tool, input and output digests, tokens, cost, latency, error). The AgenticOps service keeps
them as JSON lines per run with an index in Postgres and serves the run list, a per-run trace
view, the summary numbers, a registry and the dashboard.

[[AGENTOPS_TABLE]]

- **Budgets.** Each run kind has caps for tokens, pages, steps and dollars (`config/budgets.yaml`).
  Steps and pages are reserved before a call; cost and tokens are booked when it returns. When a
  cap is reached the run stops inside its state and asks the user; nothing is spent silently. A
  deep search always asks first, with the estimated cost.
- **Registry.** Every prompt, rubric and config file is listed with a content hash, and a verdict
  stores the versions it was made with, so a stored card can be explained later.
- **Behaviour tests.** The four required cases run in CI with the model and the network faked:
  invalid JSON from a scorer (one retry, then the hosted fallback, and an abstention if that
  fails too); a tool timeout (recorded in the trace, the run neither hangs nor fails); an empty
  source (not an error for the scout, and a scorer with no evidence abstains); a poisoned page
  (the instruction is stripped, flagged and counted, and what remains stays inside the data
  block of the prompt).
- **Guardrails.** The input rail cleans every idea, answer and niche before a model sees it: invisible and control characters are removed, text is normalised, and instruction-style phrases (override, role change, prompt extraction, concealment, verdict manipulation) are replaced and flagged; empty, too long or nonsense input is refused with a reason. On the test fixtures it flags all 8 attacks, including ones split by zero-width characters or written in full-width letters, and none of 7 harmless texts that mention instructions, scores or rules (one of them in Urdu). The Critic then checks that every claim's evidence id exists in the run and that the quoted text supports it. [[GUARDRAIL_LIVE]]
- **Drift.** [[DRIFT_TEXT]]
- **Evaluation.** [[EVAL_TEXT]]

## 7. Platform

**Pull requests.** Every change reached `main` through a pull request with an approving review.
One workflow runs 40 checks: ruff and mypy; unit tests per module; the interface's lint, type
check, tests and build; the retrieval gate; a Docker build of each of the 17 images with a
vulnerability scan (Trivy, fails on CRITICAL); validation of the manifests; the end-to-end suite
with every service wired together; and one aggregate check (`ci-ok`) for branch protection to
require. Actions are pinned by commit SHA. GitHub enforces branch protection on a private repository only on a paid plan, so until the repository is public the rule (one approving review, `ci-ok` green) was kept by hand: every pull request so far has an approving review and green checks before its merge.

**Delivery.** Jenkins runs in a container beside the cluster, configured from code (image,
pinned plugins, configuration as code). The pipeline polls the repository and runs: checkout,
build images, push to the registry, deploy with kustomize, wait for the rollouts, smoke test, and
at night the evaluation job compared with the stored baseline. Every image is tagged with the
commit SHA. A failing stage stops the pipeline, and when the deploy had started, the Deployments
it changed are rolled back. [[JENKINS_TEXT]]

**Kubernetes design.** One namespace with 15 Deployments, 3 StatefulSets (Postgres, Qdrant,
Redis) with their volumes, 4 CronJobs (three scouts and ingestion), 2 Jobs (evaluation, model
import), an Ingress, and an autoscaler on the gateway. Every pod runs as a non-root user with
readiness and liveness probes; configuration is in ConfigMaps and the keys are in one Secret
made from a file that is never committed. Five NetworkPolicies: egress is denied for every pod;
DNS and traffic inside the namespace are allowed; only pods labelled `app=tool-layer` may reach
public addresses (private ranges stay closed); ingress is allowed to the two entry points.
`scripts/netpol_test.sh` checks it on the running cluster: from the gateway pod a name lookup works but a request to `https://example.com` fails with "network is unreachable"; the same request from the tools pod returns HTTP 200; and the gateway still reaches the tools service inside the namespace. k3s enforces NetworkPolicy with its built-in controller, so no extra network plugin was needed.

**Requests and limits.** [[RESOURCES_TEXT]]

[[RESOURCES_TABLE]]

**Rollout and rollback.** [[ROLLOUT_TEXT]]

## 8. Known limits and next steps

**Limits.**

- *Hand-made labels are few.* The model comparison rests on [[N_CHECKED]] hand-checked rows and the
  threshold tuning on 40 labelled ideas. Both numbers are small: a difference of one or two ideas
  moves a rate by several points, so the tuning keeps the simplest setting near the best one and
  reports how it changes when single ideas are left out.
- *Data.* Three platforms only. Reddit was left out because its API terms forbid using content to
  train models; Product Hunt needs an account token for non-commercial use, which we did not set
  up. The YC list is an unlicensed mirror, used for retrieval only. No source gives revenue or
  funding, so Demand is judged from complaints and launches, not money.
- *Budgets.* Steps and pages are reserved before a call, so those caps are exact. Cost and tokens
  are known only when a model answers, so parallel calls can pass the dollar cap by the price of
  the calls already in flight (cents at most); the run then stops and asks.
- *One laptop.* A single-node cluster with 16 GB of memory: no high availability, and training
  and the cluster cannot run at the same time. Requests and limits come from measurements under
  light load ([[MEASURED_WHEN]]), not a load test.
- *Scoring on CPU.* The fine-tuned model answers in [[LOCAL_LATENCY]] per score on CPU, slower than the
  hosted model; the scorer falls back to the hosted model when the local one fails or is down.
- *Observability.* One dashboard page instead of Prometheus and Grafana, and drift is compared
  with the previous report only, with no alerting.
- *Branch protection* is not enforced by GitHub while the repository is private on the free plan.

**Next steps.** A fourth source (Product Hunt with a token), more labelled ideas from more
people, a GPU node or a smaller quantisation for faster local scoring, a load test to set the
autoscaler from data, and alerts on the drift flags.

[[include: docs/report/contribution.local.md]]

## Screenshots

[[SCREENSHOTS]]
