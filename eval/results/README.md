# Evaluation results

Written by `python -m iv_evaluation.run --out eval/results/` (see `jobs/evaluation/README.md`).

| File | What it is |
|---|---|
| `<timestamp>.json` | One evaluation run: the settings, every idea's human and system verdict, scores, cost, latency and behaviour checks, the confusion matrix, false GO count and rate, per-category agreement, and the comparison with the baseline. |
| `baseline.json` | The stored run that later runs are compared with: `{"created_at", "source", "metrics"}`. Written only by `--update-baseline` (or `bash scripts/check_eval.sh --update-baseline`). Commit it. |

A run exits with a non-zero code when it is worse than `baseline.json` by more than the
tolerances in `jobs/evaluation/config.yaml`. There is no baseline until the first labelled run
is stored with `--update-baseline`; look at the numbers before committing it.

Commit `baseline.json` and the run it came from. Other runs can be committed when a report refers
to them. Nothing here is a secret: runs use throwaway users and the result files hold no token
or password.
