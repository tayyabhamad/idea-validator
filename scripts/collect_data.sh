#!/usr/bin/env bash
# Fill the knowledge base on the cluster and save a snapshot of it.
#
# A LONG RUN, STARTED BY HAND. Nothing in this repository calls this script: no hook, no CI step,
# no Jenkins stage. scripts/overnight.ps1 runs it as its first step when the owner starts that.
#
# Usage:
#   bash scripts/collect_data.sh              the scouts, the ingestion job, then the snapshot
#   bash scripts/collect_data.sh --check      only check that the cluster is ready; change nothing
#   bash scripts/collect_data.sh --ingest     skip the scouts: ingest what is pending, then the snapshot
#   bash scripts/collect_data.sh --snapshot   only write the snapshot of what is in the knowledge base now
#
# Steps of the full run:
#   1. One Job per source in SOURCES, one after another, each made from its CronJob (scout-<source>).
#      A source that fails is reported and the run goes on with the next one.
#   2. The ingestion Job (made from the CronJob "ingestion"): cards, chunks and embeddings for
#      everything still pending, then the niche recompute and the drift check.
#   3. data/kb/cards.jsonl.gz and data/kb/stats.json, read through a port-forward to service/kb.
#
# Exit code 0 only when the snapshot holds at least MIN_CARDS product cards from at least
# MIN_PLATFORMS sources (the course minimum is 1,500 cards from 3 sources).
#
# Settings (environment variables):
#   SOURCES          sources to collect, in order                 (hn github yc)
#   MONTHS           complete months to cover; empty = the CronJob's own value   ()
#   SCOUT_TIMEOUT    seconds allowed for one source               (4200)
#   INGEST_TIMEOUT   seconds allowed for one ingestion job        (21600)
#   INGEST_ATTEMPTS  ingestion jobs to try while one stops early  (5)
#   MIN_CARDS        product cards the snapshot must hold         (1500)
#   MIN_PLATFORMS    sources the product cards must come from     (3)
#   OUT_DIR          where the snapshot is written                (data/kb)
#   KB_LOCAL_PORT    local port of the port-forward               (18001)
#   READY_TIMEOUT    seconds to wait for the cluster to be ready  (600)
#
# Needs: kubectl, curl, python3, and a deployed system (bash scripts/deploy.sh <tag>).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

mode="all"
case "${1:-}" in
  "") ;;
  --check) mode="check" ;;
  --ingest) mode="ingest" ;;
  --snapshot) mode="snapshot" ;;
  *) die "usage: bash scripts/collect_data.sh [--check|--ingest|--snapshot]" ;;
esac

SOURCES="${SOURCES:-hn github yc}"
MONTHS="${MONTHS:-}"
SCOUT_TIMEOUT="${SCOUT_TIMEOUT:-4200}"
INGEST_TIMEOUT="${INGEST_TIMEOUT:-21600}"
INGEST_ATTEMPTS="${INGEST_ATTEMPTS:-5}"
MIN_CARDS="${MIN_CARDS:-1500}"
MIN_PLATFORMS="${MIN_PLATFORMS:-3}"
OUT_DIR="${OUT_DIR:-$REPO_ROOT/data/kb}"
KB_LOCAL_PORT="${KB_LOCAL_PORT:-18001}"
READY_TIMEOUT="${READY_TIMEOUT:-600}"
NEEDED_DEPLOYMENTS=(tools kb analyst agentops)

require_cmd kubectl curl python3

forward_pid=""
cleanup() { [ -z "$forward_pid" ] || kill "$forward_pid" 2>/dev/null || true; }
trap cleanup EXIT

stamp() { date '+%H:%M:%S'; }

# --------------------------------------------------------------------------- checks

check_cluster() {
  # WSL stops when nothing uses it, and the cluster with it. After a cold start the API server and
  # the pods need a few minutes, so wait for them instead of failing at once.
  local deadline left name source
  deadline=$(( $(date +%s) + READY_TIMEOUT ))
  until kubectl get namespace "$NS" >/dev/null 2>&1; do
    [ "$(date +%s)" -lt "$deadline" ] || die "the cluster does not answer or the namespace $NS is missing (bash scripts/cluster_up.sh, bash scripts/deploy.sh <tag>)"
    sleep 5
  done
  for name in "${NEEDED_DEPLOYMENTS[@]}"; do
    left=$(( deadline - $(date +%s) ))
    [ "$left" -ge 30 ] || left=30
    kc rollout status "deployment/$name" --timeout="${left}s" >/dev/null 2>&1 || die "deployment/$name is not ready (kubectl -n $NS get pods)"
  done
  for source in $SOURCES; do
    kc get cronjob "scout-$source" >/dev/null 2>&1 || die "there is no CronJob scout-$source"
  done
  kc get cronjob ingestion >/dev/null 2>&1 || die "there is no CronJob ingestion"
  log "cluster ready: ${NEEDED_DEPLOYMENTS[*]} are up, CronJobs found for: $SOURCES"
}

# --------------------------------------------------------------------------- jobs

# Wait for a Job to finish. Prints progress every 5 minutes. Returns 0 when it succeeded.
wait_for_job() {
  local job="$1" timeout="$2" start now waited succeeded failed condition last_note=0
  start="$(date +%s)"
  while true; do
    succeeded="$(kc get job "$job" -o jsonpath='{.status.succeeded}' 2>/dev/null || true)"
    condition="$(kc get job "$job" -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type}{" "}{end}' 2>/dev/null || true)"
    if [ "${succeeded:-0}" != "" ] && [ "${succeeded:-0}" -ge 1 ] 2>/dev/null; then return 0; fi
    case " $condition " in
      *" Complete "*) return 0 ;;
      *" Failed "*) return 1 ;;
    esac
    now="$(date +%s)"
    waited=$((now - start))
    if [ "$waited" -ge "$timeout" ]; then
      warn "job/$job did not finish within ${timeout}s"
      return 1
    fi
    if [ $((waited - last_note)) -ge 300 ]; then
      last_note="$waited"
      failed="$(kc get job "$job" -o jsonpath='{.status.failed}' 2>/dev/null || true)"
      log "$(stamp) job/$job still running after $((waited / 60)) min (failed pods so far: ${failed:-0})"
    fi
    sleep 15
  done
}

# Run one Job made from a CronJob. Arguments: CronJob name, timeout in seconds, then optional
# arguments that replace the container's own. The Job is the one the CronJob would make, except
# that its deadline is the timeout given here: the first full run takes far longer than a
# nightly one. The name of the Job is left in LAST_JOB.
LAST_JOB=""
run_job() {
  local cronjob="$1" timeout="$2" job started code=0
  shift 2
  job="$cronjob-manual-$(date +%m%d%H%M%S)"
  LAST_JOB="$job"
  started="$(date +%s)"
  log "$(stamp) starting job/$job from cronjob/$cronjob"
  kc create job "$job" --from="cronjob/$cronjob" --dry-run=client -o json \
    | python3 -c 'import json, sys
job = json.load(sys.stdin)
job["spec"]["activeDeadlineSeconds"] = int(sys.argv[1])
if len(sys.argv) > 2:
    job["spec"]["template"]["spec"]["containers"][0]["args"] = sys.argv[2:]
json.dump(job, sys.stdout)' "$timeout" "$@" \
    | kc apply -f - >/dev/null
  wait_for_job "$job" "$timeout" || code=1
  log "$(stamp) job/$job $([ "$code" -eq 0 ] && echo finished || echo FAILED) after $((($(date +%s) - started) / 60)) min; last lines of its log:"
  kc logs "job/$job" --tail=4 2>/dev/null | cut -c1-600 | sed 's/^/      /' >&2 || true
  return "$code"
}

# The ingestion job prints one JSON summary. True when that summary lists no failed step, that
# is, when the job failed only because of its own checks (too few cards, stale data).
ingestion_steps_ok() {
  kc logs "job/$1" --tail=1 2>/dev/null | python3 -c 'import json, sys
try:
    summary = json.loads(sys.stdin.read())
except ValueError:
    sys.exit(1)
sys.exit(0 if isinstance(summary, dict) and not summary.get("errors") else 1)'
}

# Ingestion embeds every new card, so the first full run takes hours. If a run stops part of the
# way (the knowledge base restarted, a request timed out), what is still pending stays queued:
# wait for the knowledge base and run the job again, up to INGEST_ATTEMPTS times.
run_ingestion() {
  local attempt
  for attempt in $(seq 1 "$INGEST_ATTEMPTS"); do
    kc rollout status deployment/kb --timeout=900s >/dev/null 2>&1 || warn "deployment/kb is not ready"
    if run_job ingestion "$INGEST_TIMEOUT"; then
      return 0
    fi
    if ingestion_steps_ok "$LAST_JOB"; then
      warn "the ingestion job finished its steps but one of its own checks failed (see its log lines above)"
      return 0
    fi
    warn "ingestion attempt $attempt of $INGEST_ATTEMPTS stopped before the end"
  done
  return 1
}

# --------------------------------------------------------------------------- snapshot

snapshot() {
  local url="http://127.0.0.1:$KB_LOCAL_PORT" status="000"
  mkdir -p "$OUT_DIR"
  kc port-forward service/kb "$KB_LOCAL_PORT:8000" >"$OUT_DIR/.port-forward.log" 2>&1 &
  forward_pid=$!
  for _ in $(seq 1 30); do
    kill -0 "$forward_pid" 2>/dev/null || die "port-forward to service/kb stopped: $(head -c 300 "$OUT_DIR/.port-forward.log")"
    status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$url/health" || true)"
    [ "$status" = "200" ] && break
    sleep 1
  done
  [ "$status" = "200" ] || die "the knowledge base did not answer on $url/health (HTTP $status)"
  local code=0
  python3 "$REPO_ROOT/scripts/kb_snapshot.py" --kb-url "$url" \
    --out "$OUT_DIR/cards.jsonl.gz" --stats-out "$OUT_DIR/stats.json" \
    --min-cards "$MIN_CARDS" --min-platforms "$MIN_PLATFORMS" || code=$?
  kill "$forward_pid" 2>/dev/null || true
  forward_pid=""
  rm -f "$OUT_DIR/.port-forward.log"
  return "$code"
}

# --------------------------------------------------------------------------- run

check_cluster
if [ "$mode" = "check" ]; then
  exit 0
fi

if [ "$mode" = "all" ] || [ "$mode" = "ingest" ]; then
  run_started="$(date +%s)"
  if [ "$mode" = "all" ]; then
    failed_sources=""
    for source in $SOURCES; do
      if [ -n "$MONTHS" ]; then
        run_job "scout-$source" "$SCOUT_TIMEOUT" --source "$source" --months "$MONTHS" || failed_sources="$failed_sources $source"
      else
        run_job "scout-$source" "$SCOUT_TIMEOUT" || failed_sources="$failed_sources $source"
      fi
    done
    [ -z "$failed_sources" ] || warn "these sources did not finish cleanly:$failed_sources (what they stored is still ingested)"
  fi

  # The snapshot below is the final word on the numbers, so a failure here is reported, not fatal.
  run_ingestion || warn "ingestion did not finish in $INGEST_ATTEMPTS attempts: the snapshot holds what was ingested so far"
  log "$(stamp) collection finished in $((($(date +%s) - run_started) / 60)) min"
fi

log "$(stamp) writing the snapshot to $OUT_DIR"
if snapshot; then
  log "snapshot written: $OUT_DIR/cards.jsonl.gz (numbers in $OUT_DIR/stats.json)"
else
  die "the snapshot does not hold $MIN_CARDS product cards from $MIN_PLATFORMS sources (see the line above and $OUT_DIR/stats.json)"
fi
