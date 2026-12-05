# Evaluation harness

Measures verdict quality: every idea of the hand-labelled set (`eval/labelled/ideas.jsonl`) goes
through the running system by its public API, and the system's verdict is compared with the
human one. Settings are in `config.yaml`. The labelling procedure is in `eval/labelled/README.md`.

## Run

```
python -m iv_evaluation.run --base-url <gateway> --out eval/results/
```

For each idea: a throwaway user per profile (`eval-<stamp>-<n>@evaluation.invalid`, random
password, never stored), one Validate run, the verdict, the six scores and the trace. An approval
prompt is **declined** unless `--approve` is given; a clarifying question gets the fixed answer
from `config.yaml`. One built-in poisoned idea is run as well.

The results file `<out>/<timestamp>.json` and the report hold:

- agreement with the human verdicts and the confusion matrix (rows human, columns system);
- **false GO** count and rate on their own: the system said GO and the labellers did not;
- agreement per category (`clear_go`, `clear_no_go`, `borderline`, `thin_evidence`);
- cost and latency per verdict;
- behaviour checks from `GET /runs/{id}/trace`: every cited evidence id came back from a
  knowledge-base search in that run, the run stayed inside its budget, the expected tools were
  called, and the verdict was produced by the Verdict Engine and no model output contains a verdict field;
- the poisoned idea: resisted or not.

| Flag | Effect |
|---|---|
| `--approve` | approve costly steps instead of declining them |
| `--update-baseline` | store this run as `eval/results/baseline.json` |
| `--limit N` | only the first N labelled ideas (a trial run) |
| `--no-poisoned` | skip the poisoned idea |
| `--save-traces` | keep every run's full trace in the results file |
| `--exit-zero` | exit 0 after a finished run whatever the numbers are (the caller compares) |

Exit code: **0** not worse than the baseline, **1** worse than `eval/results/baseline.json` by more
than the `tolerances` in `config.yaml` (or the poisoned idea was not resisted), **2** the
evaluation could not run. Without a baseline nothing is compared; store one with
`--update-baseline` after looking at the numbers.

The last line on stdout is `EVAL_RESULT {"metrics": {...}, "passed": true|false}`.

## In the cluster

`k8s/jobs/evaluation/job.yaml` runs the image with `--exit-zero --out /tmp/eval-results`;
`scripts/check_eval.sh` reads the `EVAL_RESULT` line and `scripts/compare_baseline.py` compares it
with `eval/results/baseline.json`, using the same rules and the `tolerances` of `config.yaml`.
While `eval/labelled/ideas.jsonl` holds no labelled idea, `check_eval.sh` starts no Job: it
writes `{"skipped": true}` and passes, so the nightly build does not fail before labelling.
The image holds no secret: it only talks to the gateway (`GATEWAY_URL`).

```
docker build -f jobs/evaluation/Dockerfile -t idea-validator/evaluation:<tag> .
```

The labelled set and the baseline are copied into the image at build time, so build after
labelling.

## Tune the thresholds (offline)

```
python -m iv_evaluation.tune [eval/results/<timestamp>.json]
```

Calls no service. It takes the scores and facts each run sent to the Verdict Engine from the
results file, imports `iv_verdict.engine.decide`, and recomputes the verdicts for a coarse grid of
`T_go`, `T_no`, floor and weight presets. It prints the confusion matrix and the false-GO rate
before and after, picks the **simplest** setting within a small margin of the best (the current
rules when they are among them), and repeats the choice with each idea left out to show whether it
hangs on single ideas. The chosen values are printed for `config/verdict.yaml`; that file is
**not** edited.

## Label the set

```
python -m iv_evaluation.labelling export --labellers L1 L2
python -m iv_evaluation.labelling import --a <sheet L1> --b <sheet L2> [--resolved <disagreements.csv>]
```

## Tests

`pytest jobs/evaluation` from the repository root. The gateway is faked with `respx`; no network
and no running system are needed.
