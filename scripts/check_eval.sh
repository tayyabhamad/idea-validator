#!/usr/bin/env bash
# Run the evaluation Job and compare its result with the stored baseline.
# Jenkins runs this in its nightly stage; a result worse than the baseline fails the build.
#
# Usage:
#   bash scripts/check_eval.sh --apply <tag>                    delete the old Job, start a new one with
#                                                               the image tag <tag>, wait, compare
#   bash scripts/check_eval.sh                                  compare the Job that is already there
#   bash scripts/check_eval.sh --apply <tag> --update-baseline  store this run as the new baseline
#
# Settings:
#   EVAL_BASELINE  the stored baseline          (eval/results/baseline.json)
#   EVAL_OUT       where the report is written  (evaluation-result.json)
#   EVAL_TIMEOUT   seconds to wait for the Job  (2700)
#
# Contract with the evaluation image (jobs/evaluation): started with --exit-zero it exits 0 when
# the run finished and prints one line `EVAL_RESULT {"metrics": {...}, "passed": true|false}`.
# The comparison is done here, by scripts/compare_baseline.py, with the baseline file of this
# checkout and the tolerances of jobs/evaluation/config.yaml.
#
# The first time there is no baseline yet. Store one, look at the numbers, and commit the file:
#   bash scripts/check_eval.sh --apply <tag> --update-baseline
#
# Exit code: 0 not worse than the baseline, or skipped because eval/labelled/ideas.jsonl has no
# labelled idea yet; 1 the Job failed, printed no result, there is no baseline, or the result is worse.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

APPLY_TAG=""
UPDATE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --apply)
      [ $# -ge 2 ] || die "--apply needs an image tag"
      APPLY_TAG="$2"
      shift 2
      ;;
    --update-baseline) UPDATE=1; shift ;;
    *) die "usage: bash scripts/check_eval.sh [--apply <tag>] [--update-baseline]" ;;
  esac
done

require_cmd kubectl
PYTHON="$(command -v python3 || command -v python || true)"
[ -n "$PYTHON" ] || die "python3 is needed to run scripts/compare_baseline.py"

JOB="evaluation"
BASELINE="${EVAL_BASELINE:-$REPO_ROOT/eval/results/baseline.json}"
OUT="${EVAL_OUT:-evaluation-result.json}"
TIMEOUT="${EVAL_TIMEOUT:-2700}"
[[ "$TIMEOUT" =~ ^[1-9][0-9]*$ ]] || die "EVAL_TIMEOUT must be a number of seconds"

# Until the team has labelled ideas (eval/labelled/README.md) there is nothing to evaluate against:
# say so and pass, instead of failing every nightly build on a missing file.
LABELLED="$REPO_ROOT/eval/labelled/ideas.jsonl"
if [ "$UPDATE" -eq 0 ] && ! grep -Eq '"human_verdict": *"[A-Za-z]' "$LABELLED" 2>/dev/null; then
  log "evaluation skipped: no labelled idea in eval/labelled/ideas.jsonl yet (see eval/labelled/README.md)"
  printf '{"skipped": true, "reason": "no labelled idea in eval/labelled/ideas.jsonl yet"}\n' > "$OUT"
  exit 0
fi

WORK="$(mktemp -d)"
LOG_FILE="$WORK/evaluation-job.log"
trap 'rm -rf "$WORK"' EXIT

if [ -n "$APPLY_TAG" ]; then
  require_tag "$APPLY_TAG"
  # A Job cannot be changed once created, so every run starts with a fresh one.
  log "starting the evaluation Job with tag $APPLY_TAG"
  kc delete job "$JOB" --ignore-not-found --wait=true
  render k8s/jobs/evaluation "$APPLY_TAG" | kubectl apply -f -
else
  kc get job "$JOB" >/dev/null 2>&1 \
    || die "there is no Job '$JOB' in namespace $NS. Start one: bash scripts/check_eval.sh --apply <tag>"
fi

log "waiting for job/$JOB (up to ${TIMEOUT}s)"
finished=0
wait_for_job "$JOB" "$TIMEOUT" || finished=1

kc logs "job/$JOB" --tail=-1 > "$LOG_FILE" 2>/dev/null || warn "could not read the logs of job/$JOB"
echo "--- last lines of the evaluation output"
tail -n 30 "$LOG_FILE" || true
echo "---"

if [ "$finished" -ne 0 ]; then
  kc describe job "$JOB" | tail -n 20 >&2 || true
  die "the evaluation Job did not complete"
fi

args=(--log "$LOG_FILE" --baseline "$BASELINE" --out "$OUT")
[ "$UPDATE" -eq 0 ] || args+=(--update-baseline)

status=0
"$PYTHON" "$REPO_ROOT/scripts/compare_baseline.py" "${args[@]}" || status=$?
case "$status" in
  0) log "evaluation check passed" ;;
  1) die "the evaluation result is worse than the baseline ($BASELINE)" ;;
  *) die "the evaluation result could not be compared: no EVAL_RESULT line, or no baseline at $BASELINE (store one with --update-baseline and commit it)" ;;
esac
