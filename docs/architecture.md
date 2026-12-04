# Architecture and contracts

This file is the contract between modules. If code and this file disagree, fix one of them in the same pull request.
Data formats live in `libs/common/ivcommon/schemas.py` and are the single definition (Guide section 2).
Background and sources for every choice: [RESEARCH.md](RESEARCH.md).

## 1. Modules, images and ports

Every service listens on port 8000 inside its container and is reached by its Kubernetes Service name.
The same names are used in `docker-compose.yml`. No image contains `localhost`.

| Module | Directory | Python package | Service name | Talks to |
|---|---|---|---|---|
| M1 Web UI | `services/ui` | (React) | `ui` (port 8080) | gateway only |
| M1 API Gateway | `services/gateway` | `iv_gateway` | `gateway` | profile, orchestrator, agentops, redis |
| M2 Profile, Session, Cache | `services/profile` | `iv_profile` | `profile` | postgres, redis |
| M3 Orchestrator | `services/orchestrator` | `iv_orchestrator` | `orchestrator` | every agent service, profile, tools, redis |
| M4 Scouts | `services/scouts` | `iv_scouts` | `scouts` | tools, kb |
| M5 Tool Layer | `services/tools` | `iv_tools` | `tools` | the internet, redis |
| M6 Knowledge Base | `services/kb` | `iv_kb` | `kb` | postgres, qdrant, redis |
| M6i Ingestion job | `jobs/ingestion` | uses `iv_kb` | CronJob | kb |
| M7 Niche and Trend Analyst | `services/analyst` | `iv_analyst` | `analyst` | kb, postgres, tools |
| M8 Idea Generator agents | `services/ideation` | `iv_ideation` | `ideation` | kb, tools |
| M9 Validation agents | `services/validators` | `iv_validators` | `validators` | kb, analyst, scorer |
| M10 Scoring Model | `services/scorer` + `model-server` | `iv_scorer` | `scorer`, `model-server` (8080) | model-server, tools |
| M10t Fine-tuning | `jobs/finetune` | offline | none | runs on the laptop GPU |
| M11 Verdict Engine | `services/verdict` | `iv_verdict` | `verdict` | nothing |
| M12 Critic and Guardrails | `services/critic` | `iv_critic` | `critic` | kb, tools |
| M13 AgenticOps | `services/agentops` | `iv_agentops` | `agentops` | postgres, redis, trace volume |
| Evaluation job | `jobs/evaluation` | `iv_evaluation` | Job | gateway |

Infrastructure: `postgres` (5432), `redis` (6379), `qdrant` (6333).

### Layout of one service

```
services/<name>/
  Dockerfile            multi-stage, non-root (uid 10001), build context is the repository root
  requirements.txt      pinned with ==
  src/iv_<name>/        main.py exposes `app` built with ivcommon.service.create_app
  tests/                pytest, no network, no real model
```

Run command in every image: `uvicorn iv_<name>.main:app --host 0.0.0.0 --port 8000`.
Settings come only from environment variables (`ivcommon.settings`), with files mounted at `/config`, `/rubrics`, `/prompts`.

## 2. Rules that hold everywhere

1. **Only M11 decides the verdict.** No model output is ever used as, or allowed to adjust, the verdict.
2. **Only M5 reaches the internet.** Web fetches use `POST tools/fetch`. Hosted-model calls use `POST tools/llm`
   (helper: `ivcommon.clients.llm_json`). No other service imports an HTTP client for an external host.
3. **No claim without an evidence id.** An evidence id is `<card_id>#c<n>` and must come from a knowledge-base result
   in the same run. A scorer with nothing to cite sets `abstained: true`.
4. **Fetched text is data.** It is placed in prompts inside a delimited block and is never followed as an instruction.
5. **Everything is traced.** Each agent step, tool call and model call emits a `TraceRecord` through
   `ivcommon.trace.Tracer` under the run id. Pass `run_id` and `parent_step` on every call between services.
6. **Everything has a limit.** Retries, debate rounds, timeouts and spend are bounded by `config/budgets.yaml`.
7. **Cache keys include versions.** A verdict cache key contains the idea text hash, user id, profile version,
   rubrics version, weights version and engine version. A retrieval cache key contains the index version.
8. **Validate at the edges.** Every request and response body is one of the Pydantic models in `schemas.py`.

## 3. Internal endpoints

All bodies are JSON. Model names refer to `ivcommon/schemas.py`. Every service also has `/health`, `/ready`, `/metrics`.

### tools (M5)
| Method and path | In | Out | Notes |
|---|---|---|---|
| `POST /fetch` | `FetchRequest` | `FetchResponse` | GET only. Allow-list, per-domain rate limit, robots.txt, Redis cache, sanitiser. A refused fetch returns 200 with `blocked: true` and a `reason` |
| `POST /llm` | `LLMRequest` | `LLMResponse` | Proxy to OpenRouter. Picks the model by `tier` from `config/models.yaml`, records usage and cost, emits the `llm_call` trace, enforces the run budget |
| `GET /budget/{run_id}` | | `BudgetState` | Counters live in Redis hash `budget:<run_id>` |
| `PUT /budget/{run_id}/caps` | `BudgetExtend` (absolute caps) | `BudgetState` | Orchestrator sets caps when a run starts |
| `POST /budget/{run_id}/extend` | `BudgetExtend` | `BudgetState` | After the user approves |

A call that would exceed a cap is refused with HTTP 409 and body `{"detail": "budget_exceeded", "exceeded": [...]}`.

### kb (M6)
| Method and path | In | Out |
|---|---|---|
| `POST /search` | `SearchRequest` | `SearchResponse` (hybrid dense + BM25, RRF, cross-encoder rerank, filters) |
| `POST /cards/lookup` | `CardLookupRequest` | `CardLookupResponse` |
| `GET /cards/{card_id}` | | `IdeaCard` |
| `GET /cards?offset=&limit=&kind=` | | `{"items": [IdeaCard], "total": n}` |
| `GET /cards/vectors?offset=&limit=` | | `{"items": [{"card_id", "vector": [float]}]}` (one vector per card, for clustering) |
| `PUT /cards/niches` | `{"assignments": {card_id: niche_id}}` | `{"updated": n}` |
| `POST /raw` | `{"items": [RawItem]}` | `{"accepted": n}` |
| `POST /ingest/run` | `{"limit": n?}` | `IngestionRun` (raw items to cards: dedupe, chunk, embed, index; repeatable) |
| `GET /stats` | | `KBStats` |

### analyst (M7)
| Method and path | In | Out |
|---|---|---|
| `POST /recompute` | | `{"niches": n, "gaps": n}` |
| `GET /niches` | | `[Niche]` |
| `GET /niches/{id}/series` | | `[NichePoint]` (monthly) |
| `POST /niches/match` | `{"text", "interests": [str], "top_k": 3}` | `[Niche]` with `similarity` |
| `GET /gaps?niche_ids=a,b&limit=` | | `[Gap]` |

### ideation (M8)
| Method and path | In | Out |
|---|---|---|
| `POST /ideate` | `IdeateRequest` | `IdeasPayload` (Ideator: every idea cites gap evidence ids) |
| `POST /gaps` | `IdeasPayload` | `IdeasPayload` (Gap Analyst: adds complaints and missing features with evidence) |
| `POST /skeptic` | `SkepticRequest` | `ObjectionsResponse` (argues against each idea, with evidence ids) |

### validators (M9)
`POST /score/{scorer}` with `ScoreRequest`, returning `ScorerResult`. The four scorers and what each returns:

| `scorer` | Dimension scores | Facts it fills |
|---|---|---|
| `demand_pain` | demand_pain | `n_sources`, `n_platforms` |
| `competition_differentiation` | competition, differentiation | `duplicates` |
| `feasibility_learning` | feasibility, learning | `effort_hours` |
| `risk` | risk | `risk_blockers` |

Each scorer retrieves its own evidence from kb, computes its features in code, asks M10 for the model judgment,
then blends the two as its rubric file says. The orchestrator calls the four in parallel.

### scorer (M10)
`POST /score` with `RubricScoreRequest`, returning `DimensionScore`. Output is validated against the schema,
evidence ids must be a subset of the evidence supplied, invalid output is retried once, then the call falls back to the
hosted model and the fallback is counted. `model-server` is the llama.cpp container that holds the fine-tuned GGUF.

### verdict (M11)
| Method and path | In | Out |
|---|---|---|
| `POST /verdict` | `VerdictRequest` | `Verdict` |
| `POST /whatif` | `WhatIfRequest` | `Verdict` |
| `GET /config` | | the rules in force, with versions |

### critic (M12)
| Method and path | In | Out |
|---|---|---|
| `POST /check` | `CheckRequest` | `CheckResponse` (each claim is supported by its evidence, or not) |
| `POST /guard/input` | `InputGuardRequest` | `InputGuardResponse` (input rail) |
| `POST /guard/budget` | `BudgetGuardRequest` | `BudgetGuardResponse` (`allow` or `ask`) |

### agentops (M13)
| Method and path | In | Out |
|---|---|---|
| `POST /trace` | `TraceRecord` or a list | 202 |
| `GET /runs/{run_id}/trace` | | `[TraceRecord]` |
| `GET /runs?limit=` | | recent runs with cost, latency, status |
| `GET /summary` | | cost per verdict, latency per agent, cache hit rate, fallbacks, approvals, blocked injections |
| `GET /registry` | | prompt and rubric files with version and content hash |
| `POST /drift/run`, `GET /drift/latest` | | drift report: freshness, niche coverage, verdict distribution shift |
| `GET /dashboard` | | HTML dashboard |

### profile (M2)
Layered: routes, services, repositories. Postgres schema `app`, migrations with Alembic.

| Method and path | Purpose |
|---|---|
| `POST /users`, `POST /users/verify` | create a user (argon2 hash), check a password |
| `GET /profiles/{user_id}`, `PUT /profiles/{user_id}` | read, update (bumps `version`) |
| `POST /ideas`, `GET /ideas?user_id=`, `GET /ideas/{id}` | ideas (`source`: own or generated) |
| `POST /ideas/{id}/versions`, `GET /ideas/{id}/versions` | idea versions, each with its verdict if it has one |
| `POST /verdicts`, `GET /verdicts?idea_id=&version=` | store and read a `Verdict` with its dimension scores |
| `POST /runs`, `GET /runs/{id}`, `PATCH /runs/{id}` | run records (`RunStatus`) |
| `GET /runs/{id}/steps/{name}`, `PUT /runs/{id}/steps/{name}` | step results with an input hash, so a re-run skips unchanged steps |
| `POST /approvals`, `GET /approvals?run_id=` | approval decisions |
| `POST /conversations/{idea_id}/turns`, `GET /conversations/{idea_id}` | clarifying questions and answers |
| `GET /cache/{key}`, `PUT /cache/{key}?ttl=` | Redis cache, hit or miss is reported in the body and in metrics |

### orchestrator (M3)
| Method and path | In | Out |
|---|---|---|
| `POST /runs` | `RunStart` | 202, the run executes in the background |
| `GET /runs/{id}` | | `RunStatus` |
| `POST /runs/{id}/answer` | `{"answers": {question_id: text}}` | `RunStatus` |
| `POST /runs/{id}/approve` | `{"approve": bool}` | `RunStatus` |

### scouts (M4)
| Method and path | In | Out |
|---|---|---|
| `POST /scout` | `{"query": str?, "sources": [str], "max_pages": n, "run_id": str}` | `{"items": n, "by_source": {...}, "errors": {...}}` |

The same code runs as a CronJob: `python -m iv_scouts.run --source hn|github|yc|producthunt --months 24`.

## 4. Public API (gateway, M1)

Auth is a bearer JWT from `/auth/login`. The browser talks only to the gateway.

| Method and path | Purpose |
|---|---|
| `POST /auth/register`, `POST /auth/login` | body `{"email", "password"}`, returns `{"token", "user_id"}` |
| `GET /profile`, `PUT /profile` | `StudentProfile` |
| `POST /discover` | body `{"wish": str?}`, returns `{"run_id"}` |
| `POST /validate` | body `{"title", "text"}` or `{"idea_id"}`, returns `{"run_id", "idea_id"}` |
| `GET /runs/{id}` | `RunStatus` |
| `GET /runs/{id}/events` | Server-Sent Events of `RunEvent`, replayable with `Last-Event-ID` |
| `POST /runs/{id}/answer`, `POST /runs/{id}/approve` | answer clarifying questions, approve or decline a costly step |
| `POST /ideas/{id}/challenge` | body `{"dimension", "claim"?}`, returns `{"run_id"}` |
| `POST /ideas/{id}/whatif` | body `{"option_index": n}` or a `WhatIfChange`, returns `{"run_id"}` and creates the next version |
| `GET /ideas`, `GET /ideas/{id}/versions`, `GET /compare?a=&b=` | history, versions, side-by-side comparison on six dimensions |
| `GET /runs/{id}/trace`, `GET /ops/summary` | trace and dashboard data for the UI |
| `GET /metrics`, `/health`, `/ready` | |

## 5. Workflows (orchestrator state machines)

Both are explicit state machines: a pure `next_state(state, context)` function plus one async handler per state.
Each handler's result is stored with a hash of its inputs, so applying a what-if re-runs only the steps whose inputs changed.

**Validate:** `INTAKE` (input rail, clarifying questions only if an answer would change a gate or score) →
`EVIDENCE` (kb search; if evidence is thin, the budget guard decides `allow` or `ask`; on approval the scouts run a deep search) →
`SCORE` (four scorers in parallel) → `VERDICT` (M11) → `CHALLENGE` (Skeptic objects, Critic keeps evidence-backed objections,
M11 recomputes with the adjustments) → `CARD` (store, emit result) → `DONE`.

**Discover:** `REQUEST` → `NICHES` (analyst match + gaps) → up to 3 rounds of `IDEATE` → `GAP_ANALYSIS` → `SKEPTIC` → `CRITIC`
(ideas with an evidence-backed fatal objection are dropped) → `VALIDATE_SURVIVORS` (the Validate steps for each survivor,
bounded parallelism) → `RANK` → `DONE`.

Waiting states: `WAITING_ANSWER`, `WAITING_APPROVAL`. A run resumes when the gateway forwards the answer or decision.

## 6. Storage

| Store | Owner | Contents |
|---|---|---|
| Postgres schema `app` | profile | users, profiles, ideas, idea_versions, verdicts, dimension_scores, runs, run_steps, approvals, conversations |
| Postgres schema `kb` | kb | cards, card_sources, chunks, raw_items, ingestion_runs |
| Postgres schema `analyst` | analyst | niches, niche_stats, gaps |
| Postgres schema `ops` | agentops | traces_index, drift_reports |
| Qdrant collection `chunks` | kb | dense vector (384, cosine) + sparse `bm25`, payload: card_id, source, kind, niche_id, published_ts |
| Redis | everyone | `events:<run>` stream, `steps:<run>` counter, `budget:<run>` hash, cache keys, rate-limit buckets |
| Volume `/data/traces` | agentops | `traces/<run_id>.jsonl` |
| Git | everyone | `rubrics/`, `prompts/`, `config/`, `eval/` (versioned files) |

## 7. Testing rules

- Unit tests never touch the network or a model. HTTP between services is mocked with `respx`.
- Agent behaviour tests replay recorded model responses (`LLM_REPLAY_DIR`). The four required cases are:
  invalid JSON from a scorer, a tool timeout, an empty source, a poisoned page.
- The Verdict Engine has a test for every gate, every threshold edge, the sensitivity check and the what-if.
- Retrieval quality is gated in CI: Recall@10 on `eval/retrieval/golden.jsonl` must not fall more than 0.05 below the baseline.
