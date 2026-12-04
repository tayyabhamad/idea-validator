# AI usage log

Every use of an AI tool on this project is recorded here: what was asked for, what was produced or
changed, and why. Add a row in the same pull request as the work it describes.

| Date | Tool | Asked for | Produced or changed | Why | Checked by |
|---|---|---|---|---|---|
| 2026-12-04 | Claude Code | Read the project brief and guide; research data sources, fine-tuning, retrieval and the platform against primary sources | `docs/RESEARCH.md`, `docs/research/00` to `04` (each claim with its source, plus a list of unverified items) | Choose the stack and find the terms, limits and version traps before building | Pending review |
| 2026-12-04 | Claude Code | Design the module contract | `docs/architecture.md`, `libs/common/ivcommon/` (schemas, app factory, tracing, HTTP and model helpers), `config/*.yaml`, `CONTRIBUTING.md` | One definition of every request, response and rule so modules can be built in parallel | Pending review |
| 2026-12-04 | Claude Code | Build the Verdict Engine (M11) with unit tests | `services/verdict/` (gates, score, confidence, sensitivity, what-if, challenge; 59 tests) | Core marked component; must be deterministic and testable | Pending review |
| 2026-12-04 | Claude Code | Record design decisions | `docs/decisions/0001` to `0005` | Required decision records; written from the research notes | Pending review |
| 2026-12-04 | Claude Code (parallel sub-agents) | Build the remaining services, the web UI, the Kubernetes, CI and Jenkins files, and the fine-tuning and evaluation jobs from the contract | `services/*`, `jobs/*`, `eval/*`, `k8s/`, `.github/`, `Jenkinsfile`, `jenkins/`, `scripts/`, `rubrics/`, `prompts/` | Deadline; each builder owned separate directories and had to pass pytest, ruff and mypy | Pending review |
| 2026-12-05 | Claude Code | Get the first CI run green | Workflow installs every module's dependencies for mypy, test-only requirement files, OS security updates in every image, patched nginx base for the UI | The first real run of the pipeline failed on lint, one test job and the image scan | CI run on the pull request |
| 2026-12-05 | Claude Code | Deploy to the local cluster and test it with real data and real models | Tier settings in `config/models.yaml` (no temperature for the agent tier, no reasoning tokens), larger memory limit for the knowledge base, `scripts/collect_data.sh`, `scripts/kb_snapshot.py`, `scripts/overnight.ps1`, `scripts/setup_llama_cpp.ps1` | Found by running it: the hosted models refused the request shape, label drafts came back empty, and the knowledge base ran out of memory during ingestion | Smoke test, network policy test and a one-month collection run on the cluster |
| 2026-12-05 | Claude Code | Run one real idea through the deployed system | Knowledge base: one model call at a time in small batches, model threads matched to the pod's CPU limit, identical searches that arrive together share one computation; longer search timeout in `config/validators.yaml` | Found by running it: a run asks about fifteen searches at once, which took the knowledge base past its memory limit, and after that the searches queued until callers timed out | Unit tests, then a live run on the cluster: verdict with six scored dimensions, no failed step |
| 2026-12-05 | Claude Code | Test all services wired together and fix what does not fit | `tests/e2e/` (nine scenarios, every service's app in one process, model faked at the tool layer's edge), a CI job for it, and fixes where two services disagreed: events sent before the status was saved, a verdict cached after a declined deep search, a budget refusal turned into abstained scores, the result shape of the closing event, response shapes the UI expected; `validate.pages` lowered so a deep search always asks first | Each module passed its own tests against a fake neighbour; the mismatches only show when the real neighbours talk | Whole Python suite, ruff, mypy, UI checks, and the e2e suite in CI |

Notes

- Prompts and rubrics used by the running system are versioned files under `prompts/` and `rubrics/`,
  and the registry endpoint of the AgenticOps service lists each with a content hash.
- Labels in the fine-tuning set are drafted by a hosted model and then checked by a person. Rows a person
  checked are marked `checked: true` with the reviewer recorded; only those rows form the test set.
- Human verdicts in `eval/labelled/` are written by team members, never by a model.
