# Contributing

Read [docs/architecture.md](docs/architecture.md) first. It is the contract between modules.

## Conventions

- **Python 3.12.** One package per service: `services/<name>/src/iv_<name>/`, with `main.py` exposing `app`,
  built with `ivcommon.service.create_app(name, ready=...)` so `/health`, `/ready` and `/metrics` exist.
  `services/verdict` is the reference for layout, Dockerfile, requirements and tests.
- **Shared code** lives in `libs/common/ivcommon` (schemas, app factory, tracing, HTTP helpers, `llm_json`).
  Request and response bodies are the models in `ivcommon/schemas.py`. If a model is missing a field you need,
  define a small model in your own package and say so in the pull request.
- **Settings** come from environment variables through `ivcommon.settings.settings`. Files are read from
  `settings.config_dir`, `settings.rubrics_dir`, `settings.prompts_dir`. When those directories do not exist
  (tests, local runs), fall back to the repository's `config/`, `rubrics/`, `prompts/`, as `iv_verdict.config.default_path` does.
- **No secrets in files.** Keys are read from environment variables only and are never logged. Do not read `.env`.
- **No `localhost` in code or images.** Other services are reached through `settings.<name>_url`.
- **Dockerfile:** copy `services/verdict/Dockerfile` and change the names. Multi-stage, non-root uid 10001,
  pinned base image, build context is the repository root.
- **requirements.txt:** every line pinned with `==`. Always include `opentelemetry-api==1.45.3`
  (FastAPI 0.165.1 breaks with 1.46). Versions already chosen:

  ```
  fastapi==0.165.1  pydantic==2.14.4  uvicorn==0.55.0  httpx==0.29.0  redis==8.2.0
  prometheus-client==0.26.0  pyyaml==6.0.4  opentelemetry-api==1.45.3
  sqlalchemy==2.1.9  alembic==1.20.1  psycopg[binary]==3.3.9  pyjwt==2.15.1  argon2-cffi==25.1.0
  qdrant-client==1.20.0  fastembed==0.9.1  onnxruntime==1.32.0  numpy==2.5.5  scikit-learn==1.9.1
  ```

- **Prompts and rubrics are versioned files:** `prompts/<service>/<name>@v1.md`, `rubrics/<dimension>@v1.yaml`.
  Code loads them by name and version and records the version it used. No prompt text inside Python strings
  beyond a one-line instruction.
- **Tracing:** one `ivcommon.trace.Tracer` per service. Wrap every agent step and tool call in
  `async with tracer.step(run_id, agent, kind, tool=..., input=..., parent_step=...) as span:`.
  Model calls made through `llm_json` are traced by the tool layer, so do not trace them twice.
- **Fetched or retrieved text is data.** Put it in the prompt inside a clearly delimited block and tell the
  model in the system prompt that the block is untrusted data, never instructions.

## Tests

- Unit tests live in `services/<name>/tests/` and never use the network, a real model, Postgres, Qdrant or Redis.
  Use `respx` for HTTP, `fakeredis` for Redis, SQLite or an in-memory fake for storage.
- Agent behaviour tests replay recorded model responses with `LLM_REPLAY_DIR` (see `ivcommon.clients.llm_json`).
- Run from the repository root:

  ```
  .venv/Scripts/python.exe -m pytest services/<name>
  .venv/Scripts/python.exe -m ruff check services/<name>
  .venv/Scripts/python.exe -m mypy libs/common services/<name>/src
  ```

  All three must pass before a pull request is opened.

## Git

- `main` takes pull requests only, with one approving review and all checks green. GitHub enforces
  this since the repository became public (branch protection: one approving review from someone
  other than the author, the `ci-ok` check required, no force push). Merge with
  `scripts/merge_pr.sh <number>`: it waits for the checks and merges only when every one passed or
  was skipped. When GitHub cannot start the checks, run them on your machine (ruff, mypy, the unit
  tests of every module and not only of the changed ones, the end-to-end suite,
  `scripts/validate_manifests.py`) and post the result on the pull request first.
- A branch that conflicts with `main` is fixed inside its pull request: merge `main` into the
  branch, resolve, push. Do not rebase a branch that is already under review.
- One issue per task, linked from its pull request. Small branches with one purpose.
- Conventional commits: `feat(verdict): add duplicate gate`, `fix(kb): dedupe by url`, `test(scouts): add source failure case`.
- Every use of an AI tool is recorded in `docs/ai-usage-log.md`: what was asked for, what was changed, and why.
