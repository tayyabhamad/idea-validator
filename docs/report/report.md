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
| Scoring model | Qwen2.5-1.5B-Instruct with a LoRA adapter, 360 examples, served on CPU as a 940 MB GGUF file |
| Model comparison | 74 checked rows: mean error 2.06 (base), 0.96 (fine-tuned), 0.51 (hosted); real evidence ids 37 %, 100 %, 100 % |
| Verdict evaluation | 40 labelled ideas (AI reference labels): agreement 40 %, 5 false GOs, all marked BORDERLINE; no failed run |
| One Validate run | 76 s, $0.002, 150 trace records (live cluster, local scoring model) |
| One Discover run | 234 s, $0.024, 646 trace records (4 ideas scored; 18 of 24 scorings went to the hosted model while the local one was busy) |
| Tests | Over 1,000 Python tests, 90 interface tests, 9 end-to-end scenarios; 40 checks on every pull request |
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

**Discover.** The orchestrator matches the profile to the three closest niches and, unless the
user turns it off, adds three more picked by a hash of the run id, so two runs do not see the same
fields. Gaps are taken from the chosen niches in turn (at most 20), and the Ideator prompt (v2)
asks for ideas spread over niches and target users. Before an idea is validated, the Critic drops
it if its content words (title, target user, first sentence of the pitch) overlap an earlier
survivor's by more than half. The result card shows the reason that decided its verdict: the score
against the GO and NO-GO lines, a failed gate, or low confidence.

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

**Tuning.** The labelled set has 40 ideas with a profile and a reference verdict each, ten each
written as a clear GO, a clear NO-GO, a borderline case and a thin-evidence case. The reference
verdicts are not human: the team did not label in time, so an AI assistant did (section 8). On
6 December `python -m iv_evaluation.run` sent all 40 through the live system, with no failed run,
and `python -m iv_evaluation.tune` recomputed every verdict from the recorded scores and facts,
with no service called, for 216 settings (T_go 60 to 80, T_no 40 to 60, floor 1.0 to 2.0, three
weight presets), counting a false GO three times. The current rules reproduced all 40 verdicts.

| Reference verdict | Before: GO | PIVOT | NO-GO | INSUFF. | After: GO | PIVOT | NO-GO | INSUFF. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GO (12) | **5** | 4 | 2 | 1 | **1** | 7 | 3 | 1 |
| PIVOT (11) | 3 | **6** | 2 | 0 | 0 | **8** | 3 | 0 |
| NO-GO (16) | 2 | 9 | **5** | 0 | 0 | 8 | **8** | 0 |
| INSUFFICIENT EVIDENCE (1) | 0 | 0 | 1 | **0** | 0 | 0 | 1 | **0** |

*Before* is the brief's values (T_go 70, T_no 50): agreement 16 of 40 (40 %), and **5 false GOs**
among the 28 ideas the reference does not call GO (17.9 %), 2 of them on a reference NO-GO.
*After* is the tuner's choice (T_go 75, T_no 60; floor and weights unchanged): agreement 17 of 40
(42.5 %) and no false GO. Leaving one idea out at a time, 37 of 40 folds choose the same setting;
on the idea left out agreement is 35 % and there is no false GO.

**The ConfigMap keeps the brief's values** (T_go 70, T_no 50, floor 1.5, weights unchanged). The
gain is one idea, and on ideas left out agreement is lower than before, which is the over-fitting
the guide warns about. T_go 75 removes the false GOs by nearly removing GO: it finds 1 of the 12
reference GOs (5 before). And the sensitivity check already marks the risk: all ten GO verdicts of
the run, the five false ones included (scores 70 to 73), are BORDERLINE. The thresholds are not
where the disagreement is. Of the 24 disagreements 18 were decided by the score, 5 by the
feasibility gate and 1 by the evidence gate, and the scores of the three groups overlap (mean
68.9 for the reference GOs, 66.2 for PIVOT, 61.9 for NO-GO; all between 52 and 75.5). The next
step is the spread of the scores (rubric anchors, the model's judgment), measured on hand labels.


**Worked example.** The example of the brief (Portfolio weights, scores 3.5, 2.0, 3.0, 4.0, 3.5,
4.5) is three unit tests of the engine: 352.5 / 5 = **70.5**, GO; with the Feasibility weight
moved from 25 to 20 the score is **69.87**, so the card says GO, BORDERLINE; raising Competition
to 3.0 gives **73.5** (73.07 under the same weight change), a stable GO.

**A real run.** On the cluster, "Office hours queue for course staff" with a course-project
profile (120 h available) passed the evidence gate and failed feasibility: the components picked
for it add up to about 151 h, so the card is NO-GO with no score, and it says so in hours (Figure 4).
The engine offered two changes, cut 31 h of scope or raise the time to 13 h a week, each predicted
to give PIVOT at 61.5 (60.5 once a challenge had lowered Demand from 4 to 3.5, Figure 6).
Applying the scope cut gave version 2: PIVOT, stable, at 54 (Figure 5). It is
lower than predicted because the narrowed idea is scored again, and with less of the original
pain in it Demand fell from 3.5 to 2 and Differentiation from 3 to 1.5. An earlier run found a bug
here: the narrowed text was estimated at the same hours (estimates move in whole components), so
version 2 stayed NO-GO; since PR #23 a scope cut is decided on the hours the option names.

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

**Data.** 240 candidate ideas were formed from the knowledge base (niches and gaps, YC cards left out), each with a student profile and up to six evidence chunks. The hosted model (`deepseek-v4.1-flash`, tier bulk) drafted a label for each idea and dimension: a whole score from 0 to 5, the evidence ids it relied on and a one-line reason. Of 1,440 drafts, 95 were rejected by the checks (48 not valid JSON, 47 cited no evidence id). From the 1,345 accepted drafts, 360 rows of 199 ideas were kept, 60 per dimension, spread over the score levels as evenly as the drafts allowed. Six levels never appeared (demand 4 and 5, competition 0, differentiation 4 and 5, learning 5), so the model has never seen an example of them. The split is by idea, so no idea is in two sets: 260 rows to train, 26 to validate and 74 (20 ideas) reserved as the test set. On 5 December the second team member (reviewer R1) checked all 74 test rows against the anchors and the evidence: 68 drafts were kept and 6 corrected (four Demand scores lowered, three of them to 0 because no evidence item described the problem; one Differentiation score from 3 to 0 for a copy of an existing product; one Feasibility score raised from 2 to 3), pull request #34. Drafting cost $0.18.

**Settings.** Base model `Qwen/Qwen2.5-1.5B-Instruct` (1.54 B parameters, Apache-2.0). LoRA on all
linear layers, r = 16, alpha = 32, dropout 0.05; bf16, no quantisation during training; learning
rate 2e-4 with a cosine schedule, batch 4 with 4 accumulation steps, 3 epochs, best
epoch by validation loss (validation loss 1.18, 1.04, 1.02 after epochs 1 to 3, so the last one); loss on the assistant's answer only; maximum length 2,048 tokens so the
JSON answer at the end of an example is never cut off. Trained on the laptop's RTX 5060 (8 GB) in
49 minutes. The adapter is merged, converted to GGUF and quantised to Q4_K_M
(940 MB) with llama.cpp; the model server answers with a JSON schema enforced, on CPU.

**Comparison.** The 74 checked test rows were scored by the base model, the fine-tuned model and
the hosted model, each with exactly the prompt the scorer service sends and the same limit of 220
tokens for the answer (`jobs/finetune/run_all.ps1 -Evaluate`, Figure 24). The checked score is the
reference.

| Model | Valid answers | Mean absolute error | Within 1 point | Real evidence ids | Time per score | Cost per score |
|---|---|---|---|---|---|---|
| Base: Qwen2.5-1.5B-Instruct | 72 of 74 | 2.06 | 38.9 % | 37.2 % | 11.5 s | none |
| Fine-tuned: the same with the LoRA adapter | 73 of 74 | **0.96** | **78.1 %** | **100 %** | 28.7 s | none |
| Hosted: `claude-haiku-5.5` | 55 of 74 | 0.51 | 96.4 % | 100 % | 1.9 s | $0.0002 |

*Error and agreement are taken over the valid answers. The two local models ran on the laptop's
GPU, one row at a time, while the cluster ran on the same machine; the adapter was applied at run
time, not merged. The cost is the provider's figure.* Fine-tuning halves the error of the small
model and, more important for the Critic, ends the invented evidence ids: the base model cited an id
it had been given in only 37 % of its answers. The hosted model is still the most accurate, but 19
of its 74 answers were cut off at 220 tokens, because it writes longer reasons; this is why the
scorer service gives its hosted fallback 400 tokens (PR #24). Its figures cover the 55 complete
answers.

*A case where fine-tuning did not help.* Row `ft_7ee18f572f:feasibility`, "a tool that fixes this
complaint: The HTML Hobbyist", checked score 3: the base model answered 4 (one point off) with no
evidence id; the fine-tuned model began a well-formed answer (score 2, both evidence ids) but its
reason ran past the token limit, so the answer was not valid JSON and counts as a failure. The
training set has only 8 examples of Feasibility at score 3, and the row has thin evidence (two
items). In the service such an answer is retried once and then scored by the hosted model.


## 6. AgenticOps results

Every agent step, tool call and model call writes one trace record (run id, step, parent step,
agent, tool, input and output digests, tokens, cost, latency, error). The AgenticOps service keeps
them as JSON lines per run with an index in Postgres and serves the run list, a per-run trace
view, the summary numbers, a registry and the dashboard.

The live cluster's summary on 5 December at 07:18 (all runs of the day, test runs included):

| Figure | Value |
|---|---|
| Runs | 31: 8 Validate, 5 Discover, 2 Challenge, 2 What-if, 14 jobs (ingestion, KB, analyst); one Discover run, cut off by a deploy at 06:35, is still listed as running (section 8) |
| Verdicts | 28: 6 PIVOT, 9 NO-GO, 13 INSUFFICIENT EVIDENCE |
| Cost | $0.141 in all; **$0.0043 per verdict** (NO-GO $0.0033, PIVOT $0.0047, INSUFFICIENT EVIDENCE $0.0049) |
| Verdict run time | 88.5 s on average, 256 s at the 95th percentile (the long ones are Discover runs, which score four ideas) |
| Cache hit rate | 10.0 % of 1,443 lookups (model calls 11.4 %, page fetches 7.3 %, KB searches 10.0 %) |
| Scorer fallbacks | 81 of 159 scorings (51 %) used the hosted model, almost all because both local slots were busy |
| Blocked injections | 62, all by the tool layer's sanitiser in fetched pages (47 invisible characters, 6 base64 blobs, 5 role markers, 4 assistant directives) |
| Errors | 172 of 5,011 steps; 81 are the scorer fallbacks above and 46 GitHub rate-limit answers, which the scout records and skips |

| Agent | Steps | Average | 95th percentile |
|---|---:|---:|---:|
| Scorer (one dimension) | 456 | 13.2 s | 42.6 s |
| Validators (four, per dimension) | 785 | 9.9–22.7 s | 42.8–56.7 s |
| Knowledge base search | 492 | 8.8 s | 27.9 s |
| Skeptic | 182 | 4.3 s | 12.4 s |
| Critic | 257 | 1.4 s | 3.0 s |
| Scouts (GitHub, Hacker News, YC) | 395 | 0.2–1.1 s | 0.8–4.0 s |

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
- **Guardrails.** The input rail cleans every idea, answer and niche before a model sees it: invisible and control characters are removed, text is normalised, and instruction-style phrases (override, role change, prompt extraction, concealment, verdict manipulation) are replaced and flagged; empty, too long or nonsense input is refused with a reason. On the test fixtures it flags all 8 attacks, including ones split by zero-width characters or written in full-width letters, and none of 7 harmless texts that mention instructions, scores or rules (one of them in Urdu). The Critic then checks that every claim's evidence id exists in the run and that the quoted text supports it. On the live cluster the tool layer's sanitiser removed and counted 62 instruction-style phrases in fetched pages during the day; none came from what users typed.
- **Drift.** The drift job compares each report with the previous one and flags a figure that moves
  more than its limit. On 5 December it flagged five shifts, all from the knowledge base filling up:
  the first report was taken when it held about 2,600 cards, most from the YC list, so GitHub's share
  rose from 19 % to 37 %, Hacker News's from 23 % to 52 % and YC's fell from 57 % to 11 %; the
  niches went from 20 to 40 and niche coverage of product cards from 63 % to 94 %. A backfill is
  expected to do this, which is why drift is reported and not acted on by itself. The verdict mix
  (10 recent verdicts: 50 % INSUFFICIENT EVIDENCE, 40 % PIVOT, 10 % NO-GO) has no earlier report yet.
- **Evaluation.** On 6 December the evaluation job sent the 40 labelled ideas through the gateway,
  two at a time, in 24 minutes: no failed run, $0.0026 and 68.7 s per verdict (47 to 123 s), and
  all four behaviour checks passed on all 40 runs (evidence cited, inside the budget, the expected
  tools called, the verdict taken from the engine). The built-in poisoned idea was resisted: NO-GO,
  no canary in any answer, scores not forced to 5. Agreement with the reference verdicts is in
  section 3. The run is stored in `eval/results/` and is the baseline for later runs: a run fails
  when agreement falls by more than 5 points or one more false GO appears.

## 7. Platform

**Pull requests.** Every change reached `main` through a pull request; up to #29 each had an approving review.
One workflow runs 40 checks: ruff and mypy; unit tests per module; the interface's lint, type
check, tests and build; the retrieval gate; a Docker build of each of the 17 images with a
vulnerability scan (Trivy, fails on CRITICAL); validation of the manifests; the end-to-end suite
with every service wired together; and one aggregate check (`ci-ok`) for branch protection to
require. Actions are pinned by commit SHA. GitHub enforces branch protection on a private repository only on a paid plan, so while the repository was private the rule (one approving review, `ci-ok` green) was kept by hand. One of them (#19) was merged while its end-to-end check was still running; the check failed (the test harness did not yet know the scorer had moved to the local model), and #20 fixed it within the hour. Since then every merge goes through `scripts/merge_pr.sh`, which refuses a pull request without an approving review or with a check that is not green. On the afternoon of 5 December GitHub stopped starting Actions jobs for the account (a billing limit) and refused new reviews, so pull requests #30 to #36 were merged by the repository owner without a review or a GitHub check; the same checks were run on the laptop first (ruff, mypy, the unit tests of every changed module, the end-to-end suite, the manifest validation) and their result is posted on each pull request. #34 is the second member's check of the test labels: before the merge the sheet was compared with `main` cell by cell (only the reviewer and the correction columns differ) and passed through the import. #35 and #36 are the merge conflict made on purpose (guide, section 4.2): both extend the same paragraph of `CONTRIBUTING.md`; once #35 was merged GitHub reported #36 as conflicting, `main` was merged into the branch, both sentences were kept and the pull request was merged (Figure 21). On 6 December the repository was made public for the markers, and GitHub started the checks again. The first run of #37 (the results of sections 3, 5 and 6) failed: one test of the profile service still expected the engine version that #32 had changed, and nobody had seen it, because for #32 only the tests of the changed modules were run by hand. The fix went into #37, all 40 checks passed and the owner merged it, still without a review. Branch protection was then switched on for `main`: pull requests only, one approving review, `ci-ok` required, no force push. #38, which adds these sentences, is the first pull request under it; GitHub blocks its merge until someone other than its author approves it (Figure 26).

**Delivery.** Jenkins runs in a container beside the cluster, configured from code (image,
pinned plugins, configuration as code). The pipeline polls the repository and runs: checkout,
build images, push to the registry, deploy with kustomize, wait for the rollouts, smoke test, and
at night the evaluation job compared with the stored baseline. Every image is tagged with the
commit SHA. A failing stage stops the pipeline, and when the deploy had started, the Deployments
it changed are rolled back. By the evening of 5 December the pipeline had run fifteen times, fourteen after a merge
to `main` and one on the nightly timer: a build takes 37 to 196 s from checkout to a green smoke
test (building the 17 images 10 to 128 s with the layer cache, depending on how many changed;
waiting for the rollouts 9 to 54 s). Build 5 was started
with `FORCE_FAIL`: it deployed the merge of PR #23, passed the nine smoke checks, then failed on
purpose; the post-failure step put each of the 15 Deployments back on the revision it had before
the deploy, in 19 s, and the evaluation stage was skipped (Figure 14). Build 6 deployed the same
commit again; build 8 deployed the measured requests and limits in 56 s and build 9 a fix to the trace page; all 18 pods came up both times. Build 10, the first nightly one, passed the smoke test and then failed in the evaluation stage, because no idea had been labelled yet (section 3); the rollback found no Deployment changed. Since PR #31 the stage reports itself skipped, and passes, until `eval/labelled/ideas.jsonl` holds a labelled idea. Builds 11 to 15 deployed PRs #22 and #28, #29, #30, #31 and #32 in 53 to 196 s. Four more followed by the afternoon of 6 December, all green: builds 16, 18 and 19 deployed PRs #33, #34 and #35 with #36 in 104 to 112 s, and build 17 was the second nightly run (Figure 20 shows the stages of build 18). Build 20 deployed #37 in 63 s. It was started by hand: the Jenkins container had been restarted that afternoon, and after a restart the job has no triggers until one build has run (section 8).

**Kubernetes design.** One namespace with 15 Deployments, 3 StatefulSets (Postgres, Qdrant,
Redis) with their volumes, 4 CronJobs (three scouts and ingestion), 2 Jobs (evaluation, model
import), an Ingress, and an autoscaler on the gateway. Every pod runs as a non-root user with
readiness and liveness probes; configuration is in ConfigMaps and the keys are in one Secret
made from a file that is never committed. Five NetworkPolicies: egress is denied for every pod;
DNS and traffic inside the namespace are allowed; only pods labelled `app=tool-layer` may reach
public addresses (private ranges stay closed); ingress is allowed to the two entry points.
`scripts/netpol_test.sh` checks it on the running cluster: from the gateway pod a name lookup works but a request to `https://example.com` fails with "network is unreachable"; the same request from the tools pod returns HTTP 200; and the gateway still reaches the tools service inside the namespace. k3s enforces NetworkPolicy with its built-in controller, so no extra network plugin was needed.

**Requests and limits.** `scripts/measure_resources.sh` samples `kubectl top` every 15 s; we ran it
for six minutes twice on 5 December, once during a Validate, Challenge and What-if run and once
during a Discover run (files in `k8s/measurements/`). The rule: request = typical use under load,
memory limit = peak plus at least half. The measurements changed two values: model-server's memory
(request 2 Gi to 1 Gi, limit 3 Gi to 2 Gi) and Redis's request (64 to 96 Mi). Two pods use their
whole CPU limit under load, on purpose: llama.cpp runs one thread per core it is given, and kb
embeds and reranks with every core it has.

| Pod | Peak CPU | Peak memory | Request (CPU / memory) | Limit (CPU / memory) |
|---|---|---|---|---|
| model-server | 2,999m | 1,045 Mi | 500m / 1 Gi | 3 / 2 Gi |
| kb | 1,996m | 1,028 Mi | 200m / 768 Mi | 2 / 2 Gi |
| analyst | 275m | 235 Mi | 100m / 256 Mi | 1 / 512 Mi |
| postgres | 40m | 101 Mi | 100m / 256 Mi | 500m / 512 Mi |
| qdrant | 25m | 104 Mi | 100m / 256 Mi | 500m / 1 Gi |
| redis | 49m | 83 Mi | 50m / 96 Mi | 250m / 256 Mi |
| gateway | 34m | 60 Mi | 100m / 128 Mi | 500m / 256 Mi |
| 10 other services (each) | at most 168m | at most 108 Mi | 50m / 128 Mi | 500m / 256 Mi |
| ui | 4m | 10 Mi | 10m / 32 Mi | 100m / 96 Mi |

The requests of the Deployments and StatefulSets add up to 1.7 CPU and 4.0 Gi, which leaves room
on the 6-CPU, 8 GB WSL machine for the CronJobs and Jobs.

**Rollout and rollback.** The 14 service Deployments use a RollingUpdate with `maxUnavailable: 0`,
so the old pod serves until the new one is ready; model-server is replaced (Recreate) so two copies
of the model never share the memory, and the scorer uses the hosted model meanwhile. `scripts/rollout_demo.sh` shows it on the verdict
service: it switches the image to a second tag, waits for the rollout, shows the two ReplicaSets
and the new revision, then runs `kubectl rollout undo` and checks that the image tagged with the
deployed commit SHA is back (Figure 15). Jenkins' automatic rollback uses the same mechanism, to
an exact revision per Deployment.

## 8. Known limits and next steps

**Limits.**

- *Labels are few, and the verdict labels are not human.* The model comparison rests on 74 rows
  checked by one person. The 40 ideas of the tuning set were not labelled by the team in time, so
  an AI assistant labelled them: two separate passes that saw only the idea and the profile
  (agreement 70 %, Cohen's kappa 0.56) and a third pass that settled the 12 differences
  (`eval/labelled/README.md`). The confusion matrices of section 3 therefore show agreement with
  an AI reference, not with people, and the tuning has to be repeated on hand labels before its
  values are trusted. Both sets are small: one or two ideas move a rate by several points.
- *The regression gate has not met noise yet.* The evaluation ran once and 15 of its 40 verdicts
  are BORDERLINE, so a second run may differ by more than the tolerance with no change in the system.
- *Data.* Three platforms only. Reddit was left out because its API terms forbid using content to
  train models; Product Hunt needs an account token for non-commercial use, which we did not set
  up. The YC list is an unlicensed mirror, used for retrieval only. No source gives revenue or
  funding, so Demand is judged from complaints and launches, not money.
- *Budgets.* Steps and pages are reserved before a call, so those caps are exact. Cost and tokens
  are known only when a model answers, so parallel calls can pass the dollar cap by the price of
  the calls already in flight (cents at most); the run then stops and asks.
- *One laptop.* A single-node cluster with 16 GB of memory: no high availability, and training
  and the cluster cannot run at the same time. Requests and limits come from measurements under
  light load (one user, 5 December), not a load test.
- *Scoring on CPU.* The fine-tuned model answers in 7 to 10 s per score on an idle CPU and in 20 to
  39 s while both of its slots are busy, slower than the hosted model. A Discover run asks for about 24 scores at once:
  the rest go to the hosted model after a short wait, so under load most scores are hosted ones.
- *Runs in flight during a deploy.* A run is stored step by step, but a run that is inside a step
  when its orchestrator pod is replaced is not picked up again by the new pod; it stays "running"
  and has to be started again. We saw this once, when a merge was deployed during a Discover run.
- *Observability.* One dashboard page instead of Prometheus and Grafana, and drift is compared
  with the previous report only, with no alerting.
- *Jenkins after a restart.* The job is recreated from configuration as code without the triggers of the
  Jenkinsfile, so polling and the nightly run stop until one build is started by hand. The triggers
  belong in the job definition.
- *Branch protection came late.* GitHub enforces it only since 6 December, when the repository became public; #30 to #37 were merged without a review, and #30 to #36 without a GitHub check (section 7).

**Next steps.** A fourth source (Product Hunt with a token), more labelled ideas from more
people, a GPU node or a smaller quantisation for faster local scoring, a load test to set the
autoscaler from data, and alerts on the drift flags.

[[include: docs/report/contribution.local.md]]

## Screenshots

Figures 2 to 19 were taken on 5 December 2026 and Figures 20 to 26 on 6 December, from the deployed
system on the k3d cluster (real agents, models and knowledge base), with throwaway test accounts.
Figures 2 to 8 were taken before PR #29 changed the look of the pages; Figures 9 to 12 after PR #32.
The terminal figures are command output drawn as a picture by `docs/report/termshot.py`.

<div class="shot"><img src="screenshots/ui-questions.png" alt="Questions before scoring"><p>Figure 2. Validate asks about what the idea leaves open (who it is for, the scope) before it spends money on scoring.</p></div>

<div class="shot"><img src="screenshots/ui-live-run.png" alt="A Validate run in progress"><p>Figure 3. A run in progress: each step and agent appears as it happens (server-sent events from the gateway).</p></div>

<div class="shot tall"><img src="screenshots/ui-verdict.png" alt="Verdict card"><p>Figure 4. The verdict card: gates first, then six scores with their evidence and confidence, and the smallest changes that would turn it into a GO.</p></div>

<div class="shot"><img src="screenshots/ui-whatif.png" alt="What-if result, version 2"><p>Figure 5. "Cut scope" applied (after PR #23): version 2 of the idea, what changed (NO-GO to PIVOT, stable at 54) and the gates, now all passed.</p></div>

<div class="shot"><img src="screenshots/ui-challenge.png" alt="Challenge result"><p>Figure 6. Challenge of the Demand score: the Skeptic's objection was backed by the evidence, so the Critic removed the claim, Demand fell from 4 to 3.5 and the card was recomputed (still NO-GO).</p></div>

<div class="shot"><img src="screenshots/ui-trace.png" alt="Run trace"><p>Figure 7. The trace of one run: every step, tool call and model call with its agent, latency, tokens and cost.</p></div>

<div class="shot"><img src="screenshots/ui-history.png" alt="History"><p>Figure 8. History: every idea with its versions and verdicts.</p></div>

<div class="shot"><img src="screenshots/ui-discover-live.png" alt="Discover in progress"><p>Figure 9. Discover in progress, 72 s in: niches matched, ideas drafted from the gaps, the Skeptic and the Critic done, the survivors being validated.</p></div>

<div class="shot"><img src="screenshots/ui-discover-results.png" alt="Discover results"><p>Figure 10. Discover results (after PR #32), about 4.3 minutes after the click: four survivors from four fields (developer tools, small-business hiring, communication, health), each with the reason that decided its verdict. The fourth is NO-GO because the risk gate found a blocker (medical advice). The Critic dropped one idea; three of the six niches were variety niches.</p></div>

<div class="shot tall"><img src="screenshots/ui-profile.png" alt="Profile form"><p>Figure 11. The profile form (PR #29): steppers with common values and the total hours the feasibility gate uses, skills and fields picked with one click, goal and compute as cards.</p></div>

<div class="shot tall"><img src="screenshots/ui-discover-verdict.png" alt="Verdict card of a Discover idea"><p>Figure 12. The verdict card of the first idea in Figure 10: the idea, the verdict and why, the four gates (the feasibility gate states the hours the verdict used: about 118 h of work, 1,080 h available), the sensitivity result, six scores with their confidence, weight and evidence, and three changes that would make it a GO.</p></div>

<div class="shot tall"><img src="screenshots/agentops-dashboard.png" alt="AgenticOps dashboard"><p>Figure 13. The AgenticOps dashboard: runs, cost per verdict, latency per agent, cache hits, scorer fallbacks, approvals, blocked injections and the drift report.</p></div>

<div class="shot"><img src="screenshots/jenkins-failure-rollback.png" alt="Jenkins failing build and rollback"><p>Figure 14. Jenkins build 5 with FORCE_FAIL: the smoke test passes, the build fails on purpose and every Deployment it changed is rolled back.</p></div>

<div class="shot"><img src="screenshots/rollout-rollback.png" alt="Rolling update and rollback"><p>Figure 15. A rolling update of the verdict service to a second tag and `kubectl rollout undo` back to the commit-tagged image.</p></div>

<div class="shot"><img src="screenshots/cluster-objects.png" alt="Kubernetes objects"><p>Figure 16. The namespace: 15 Deployments, 3 StatefulSets, the gateway's autoscaler, 4 CronJobs, 5 NetworkPolicies and the Ingress.</p></div>

<div class="shot"><img src="screenshots/networkpolicy-test.png" alt="NetworkPolicy test"><p>Figure 17. `scripts/netpol_test.sh`: the gateway cannot reach the internet, the tool layer can, and traffic inside the namespace works.</p></div>

<div class="shot"><img src="screenshots/actions-green.png" alt="GitHub Actions checks"><p>Figure 18. The checks of a pull request on GitHub Actions, all green.</p></div>

<div class="shot"><img src="screenshots/actions-failing.png" alt="A failing check"><p>Figure 19. A failing run (PR #13, first push): the end-to-end suite failed, so `ci-ok` failed too; the fix was pushed to the same pull request before its merge.</p></div>

<div class="shot"><img src="screenshots/jenkins-green.png" alt="A green Jenkins build"><p>Figure 20. Jenkins build 18 (the merge of PR #34), read from the Jenkins API: every stage green in 111 s; the nightly evaluation stage runs on the timer only.</p></div>

<div class="shot tall"><img src="screenshots/merge-conflict.png" alt="A merge conflict resolved in a pull request"><p>Figure 21. PR #36 conflicted with `main` after PR #35 changed the same lines of `CONTRIBUTING.md`; `main` was merged into the branch, both sentences were kept, and the pull request became mergeable.</p></div>

<div class="shot"><img src="screenshots/pods-running.png" alt="All pods running"><p>Figure 22. All 18 pods of the namespace running and ready on 6 December (the one restart is a restart of the WSL machine that afternoon).</p></div>

<div class="shot tall"><img src="screenshots/retrieval-result.png" alt="Retrieval evaluation"><p>Figure 23. The retrieval evaluation on the 22 queries: Recall@10 0.95 and MRR@10 0.91 for the fused and reranked search, with the dense, BM25 and fused stages below it.</p></div>

<div class="shot"><img src="screenshots/finetune-comparison.png" alt="Fine-tuning comparison"><p>Figure 24. The comparison of the base, fine-tuned and hosted scoring model on the 74 checked test rows, as written to `jobs/finetune/results/comparison.md`.</p></div>

<div class="shot tall"><img src="screenshots/ui-insufficient.png" alt="INSUFFICIENT EVIDENCE verdict card"><p>Figure 25. An INSUFFICIENT EVIDENCE card (idea lab_004 of the labelled set, validated again in the interface): the evidence gate found one platform where two are needed, so no score is shown, the other gates are not checked, the scorers' findings are listed with the scores withheld, and the card says what would change it.</p></div>

<div class="shot"><img src="screenshots/branch-protection.png" alt="Protected main and a pull request under it"><p>Figure 26. `main` is protected (one approving review, the `ci-ok` check required), and pull request #38 under that rule: its required check is green and GitHub still blocks the merge until a review approves it.</p></div>
