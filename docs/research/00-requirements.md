# 00 · Requirements read-through

Source: `Project.pdf` (description, 6 pages) and `Project_Guide.pdf` (guide, 8 pages). This note turns the two
documents into a checklist, lists the places where the brief is ambiguous, and proposes how to settle each one.
Nothing here comes from outside the two PDFs.

## 1. Hard minimums (numbers the markers can count)

| Requirement | Minimum | Where |
|---|---|---|
| Data sources | 3 | Desc. M4, M6i |
| Idea cards | 1,500, from at least 3 sources | Desc. M6i |
| Retrieval test queries (hand-written) | 20 | Desc. M6 |
| Fine-tuning examples | 300, covering all six dimensions and all score levels | Desc. M10, Guide 6.1 |
| Hand-checked examples (used as the test set) | 60 | Desc. M10, Guide 6.1 |
| Scoring model size | 1B to 3B parameters, LoRA or QLoRA | Desc. M10 |
| Distinct Docker images | 6 (one per module is the stated rule) | Guide 4.4 |
| Debate rounds in Discover | at most 3 | Desc. Fig. 2 |
| Behaviour tests | invalid JSON from a scorer, tool timeout, empty source, poisoned page | Guide 7 |
| Design decision records | 3 | Desc. 6, Guide 11.1 |
| Report | 10 pages, screenshots not counted | Desc. 6 |
| Rubric files | one per dimension, anchors for every score 0 to 5, one worked example per level | Guide 10 |
| Sensitivity runs per verdict | 14 (6 weights x 2 directions + least confident score x 2) | Desc. 5.3, Guide 2.3 |

## 2. What the user can do, mapped to modules and endpoints

| # | Capability | Endpoint (M1) | Modules involved |
|---|---|---|---|
| U1 | Sign up, log in, save profile | `POST /auth/register`, `/auth/login`, `GET/PUT /profile` | M1, M2 |
| U2 | Discover ideas | `POST /discover` | M3, M7, M8, M12, M9, M10, M11 |
| U3 | Watch agents live | `GET /runs/{id}/events` (SSE) | M1, M3, M13 |
| U4 | Approve or decline a costly deep search | `POST /runs/{id}/approve` | M3, M12, M13 |
| U5 | Validate own idea, answer clarifying questions | `POST /validate`, `/runs/{id}/answer` | M3, M6, M4, M5, M9 |
| U6 | Read a verdict card | `GET /runs/{id}` | M11, M1 |
| U7 | "What would make this GO?" and apply it (version 2) | `POST /ideas/{id}/whatif` | M11, M9, M2 |
| U8 | Challenge a claim | `POST /ideas/{id}/challenge` | M8 (Skeptic), M12, M11 |
| U9 | History and comparison | `GET /ideas`, `/ideas/{id}/versions`, `/compare` | M2, M1 |
| U10 | See why a verdict is INSUFFICIENT EVIDENCE | part of the verdict card | M11, M1 |

Every service also exposes `/health` and `/ready`. M1 exposes `/metrics`.

## 3. The verdict engine, checked by hand

The engine (M11) is plain code with no model. Order of evaluation (Desc. Fig. 4):

1. Evidence gate: 3+ independent sources on 2+ platforms, else INSUFFICIENT EVIDENCE.
2. Feasibility gate: estimated build effort fits the student's hours, else NO-GO with the hours gap.
3. Risk gate: no legal or safety blocker, else NO-GO naming the blocker.
4. Duplicate gate: no same-user clone unless Differentiation is 3 or more, else NO-GO naming the product.
5. Weighted score = sum(weight x score) / 5, on a 0 to 100 scale. Weights come from the goal and add to 100.
6. Confidence = 0.7 x mean dimension confidence + 0.3 x min(1, sources / 5). Below 0.5 gives INSUFFICIENT EVIDENCE.
7. Score >= T_go (70) and no score below the floor (1.5) on the first five dimensions gives GO.
   Otherwise score >= T_no (50), or a floor breach, gives PIVOT naming the weakest dimension. Below T_no gives NO-GO.
8. Sensitivity: each weight +/- 20 percent with the difference shared among the others in proportion, and the least
   confident score +/- 1. If any run changes the verdict, stability is BORDERLINE and the card shows what flips it.
9. Challenge: each objection the critic accepts lowers the matching score by 0.5 (1.0 at most) and its confidence by 0.1.
10. What-if: the smallest change that changes the verdict. Applying it re-runs the scorers and the engine as a new version.

I recomputed the worked example in Desc. 5.4 and it holds, which gives three ready-made unit tests:

| Case | Calculation | Result |
|---|---|---|
| Base (Portfolio weights 15/15/15/25/10/20) | (52.5 + 30 + 45 + 100 + 35 + 90) / 5 | 70.5, GO |
| Feasibility weight 25 to 20, the 5 points shared over the other 75 | (56 + 32 + 48 + 80 + 37.33 + 96) / 5 | 69.87, PIVOT, so BORDERLINE |
| What-if: Competition 2.0 to 3.0 | 367.5 / 5, and 365.33 / 5 under the same weight change | 73.5 and 73.07, stable GO |

## 4. Ambiguities in the brief, and the proposed reading

| # | Ambiguity | Proposed reading |
|---|---|---|
| A1 | Six dimensions but M9 names four scorers. "Learning and portfolio value" has no scorer. | Four scorers produce six scores: Competition and Differentiation returns two, and the Feasibility scorer also returns Learning, since both depend on the student's profile. Record this as a design decision. |
| A2 | "Only M5 reaches the internet", yet agents and the scorer fallback call a hosted model. | Hosted-model calls also go through M5 (an LLM proxy route). The NetworkPolicy then holds without exceptions, and M5 becomes the one place where tokens, cost and budgets are counted. |
| A3 | Fig. 4 shows BORDERLINE only on the GO branch, but 5.3 says any flipped run makes the card BORDERLINE. | Keep four verdicts. `stability` is a separate field (STABLE or BORDERLINE), computed for every idea that reaches scoring. This matches the JSON in Guide 2.3. |
| A4 | "Independent sources" in the evidence gate is not defined. | Distinct cards with distinct URLs. Platforms are the source names (hackernews, github, yc, ...). |
| A5 | "Estimated build effort" has no formula. | Effort in hours is a computed feature from the Feasibility scorer. Hours available = hours_per_week x weeks_available x team_size. The gate compares the two and states the gap. |
| A6 | The floor applies to "the first five dimensions". | Learning is excluded from the floor check, as written. |
| A7 | The brief says groups of 2. The team has three people. | Needs the instructor's answer. The contribution table template has two member columns. |
| A8 | M2 asks for a layered backend "as in Assignment 1". | Routes, services, repositories as separate layers in the profile service, with migrations. |

## 5. Things only people can do

| Task | Who | Notes |
|---|---|---|
| Hand-check 60 drafted labels | team | A review sheet with the draft score, evidence and rubric anchor will be prepared. Each checked row is marked with who checked it. |
| Label the verdict tuning set (about 40 ideas with profiles) | two members independently, then resolve | Clear GO, clear NO-GO, borderline and thin-evidence cases. Never used for training. |
| Own commits and pull request reviews | each member | The contribution table must match git history. |
| The deliberate merge-conflict pull request | two members | Two branches edit the same lines. Keep the screenshot. |
| Sign the contribution table | all members | |
| Explain the whole system in the viva | all members | |

## 6. Submission checklist

- [ ] GitHub repository the markers can open: code, Dockerfiles, workflows, Jenkinsfile, `k8s/`, fine-tuning data and scripts, rubrics, evaluation sets, README.
- [ ] Report PDF, at most 10 pages plus screenshots, with the sections listed in Desc. 6.
- [ ] Screenshots with captions: protected main and a pull request with required checks; the merge-conflict pull request; a green and a failing GitHub Actions run; a green and a failing Jenkins run; all pods running; a rollout and a rollback; the NetworkPolicy test; the interface (profile, Discover results, verdict card, challenge, what-if version 2, INSUFFICIENT EVIDENCE); a trace, the dashboard and a drift report; the retrieval result and the fine-tuning comparison.
- [ ] AI-usage log and at least 3 design decision records.
- [ ] Signed contribution table that matches git history.

## 7. Mistakes the guide warns about (Guide 12), as rules for the build

1. No single long prompt. Every agent has its own prompt, and retries, debate rounds and spend all have limits.
2. Cache keys include the profile version and the rubric version.
3. Only M11 decides or adjusts the verdict.
4. No score or claim without an evidence id. No competitor that is not in the knowledge base.
5. The browser talks only to M1. No `localhost` baked into an image.
6. Retrieval is measured, not eyeballed. Chunks keep their card id.
7. Generated ideas are not renamed copies of existing products, and they respect the student's hours.
8. A thin version of everything runs end to end on Kubernetes early. Docker, Jenkins and Kubernetes are not left to the last days.
