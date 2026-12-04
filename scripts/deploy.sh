#!/usr/bin/env bash
# Deploy one image tag to the cluster: render kustomize with the tag, apply, wait for every rollout.
#
# Usage:
#   bash scripts/deploy.sh <tag>              render, apply, then wait for every rollout
#   bash scripts/deploy.sh --no-wait <tag>    render and apply only
#   bash scripts/deploy.sh --wait-only <tag>  only wait for the rollouts (after --no-wait)
#   bash scripts/deploy.sh --render <tag>     print the manifests and change nothing
#   bash scripts/deploy.sh --rollback         put back the Deployments that the last deploy changed
#
# <tag> is the commit SHA the images were built and pushed with. "latest" is refused.
# Needs the Secret iv-secrets first: bash scripts/create_secrets.sh
#
# model-server stays at 0 replicas until a model has been imported with scripts/import_model.sh
# (the pod cannot start without a model file); every other workload must become ready.
# ROLLOUT_TIMEOUT (default 300s) is the time allowed for each workload.
#
# --rollback: before applying, every deploy writes the revision of each Deployment to
# k8s/.deploy-state (not committed). --rollback returns exactly the Deployments whose revision
# changed since then to that revision, and touches nothing else, so it is safe to run after a
# deploy that changed nothing. Jenkins runs it when a stage after the deploy fails.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

mode="all"
case "${1:-}" in
  --no-wait) mode="apply"; shift ;;
  --wait-only) mode="wait"; shift ;;
  --render) mode="render"; shift ;;
  --rollback) mode="rollback"; shift ;;
esac
TAG=""
if [ "$mode" = "rollback" ]; then
  [ $# -eq 0 ] || die "usage: bash scripts/deploy.sh --rollback"
else
  [ $# -eq 1 ] || die "usage: bash scripts/deploy.sh [--no-wait|--wait-only|--render] <tag>, or --rollback"
  TAG="$1"
  require_tag "$TAG"
fi
require_cmd kubectl

ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-300s}"
DATASTORES=(postgres redis qdrant)
STATE_FILE="${DEPLOY_STATE:-$REPO_ROOT/k8s/.deploy-state}"
REVISION='{.metadata.annotations.deployment\.kubernetes\.io/revision}'
RENDERED=""
trap '[ -z "$RENDERED" ] || rm -f "$RENDERED"' EXIT

# The ConfigMaps are generated from a mirror of config/, rubrics/ and prompts/. Refresh it, so
# what is deployed is always what is in the working tree.
sync_files() {
  local python
  python="$(command -v python3 || command -v python || true)"
  [ -n "$python" ] || die "python3 is needed to run scripts/sync_config.py"
  "$python" "$REPO_ROOT/scripts/sync_config.py" >&2
}

# True once scripts/import_model.sh has put a model on the model-store volume.
model_imported() {
  local value
  value="$(kc get pvc model-store -o jsonpath='{.metadata.annotations.iv-model-sha256}' 2>/dev/null || true)"
  [ -n "$value" ]
}

# "name revision" of every Deployment, as it is now.
record_revisions() {
  local template="{range .items[*]}{.metadata.name}{\" \"}${REVISION}{\"\n\"}{end}"
  kc get deployments -o jsonpath="$template" > "$STATE_FILE" 2>/dev/null || : > "$STATE_FILE"
}

rollback() {
  [ -f "$STATE_FILE" ] || die "no record of the state before the last deploy ($STATE_FILE): nothing rolled back"
  local name before now changed=()
  while read -r name before; do
    [ -n "$name" ] && [ -n "$before" ] || continue
    now="$(kc get deployment "$name" -o jsonpath="$REVISION" 2>/dev/null || true)"
    if [ -n "$now" ] && [ "$now" != "$before" ]; then
      log "rolling $name back to revision $before (the last deploy made revision $now)"
      kc rollout undo "deployment/$name" --to-revision="$before" || warn "could not roll back $name"
      changed+=("$name")
    fi
  done < "$STATE_FILE"
  rm -f "$STATE_FILE"   # the recorded revision numbers are gone after an undo
  if [ "${#changed[@]}" -eq 0 ]; then
    log "nothing to roll back: no Deployment changed since the last deploy started"
    return 0
  fi
  for name in "${changed[@]}"; do
    if [ "$(kc get deployment "$name" -o jsonpath='{.spec.replicas}')" = "0" ]; then
      continue
    fi
    kc rollout status "deployment/$name" --timeout="$ROLLOUT_TIMEOUT" || warn "$name is not ready after the rollback"
  done
  log "rolled back: ${changed[*]}"
  kc get deployments -o wide
}

show_problem() {
  warn "rollout of $1 did not finish. Current state:"
  kc get pods -o wide >&2 || true
  kc get events --sort-by=.lastTimestamp 2>/dev/null | tail -n 15 >&2 || true
}

apply_all() {
  rm -f "$STATE_FILE"   # a record from an earlier deploy must never be used for this one
  kc get secret iv-secrets >/dev/null 2>&1 \
    || die "the Secret iv-secrets does not exist in namespace $NS. Run: bash scripts/create_secrets.sh"

  RENDERED="$(mktemp)"
  render "$OVERLAY" "$TAG" > "$RENDERED"
  [ -s "$RENDERED" ] || die "kustomize rendered nothing from $OVERLAY"

  record_revisions

  # Data stores first, so the services do not start (and restart) against a database that is not up.
  log "applying the data stores"
  kubectl apply -f "$RENDERED" -l iv-tier=datastore
  local store
  for store in "${DATASTORES[@]}"; do
    kc rollout status "statefulset/$store" --timeout="$ROLLOUT_TIMEOUT" || { show_problem "$store"; exit 1; }
  done

  log "applying everything with tag $TAG"
  kubectl apply -f "$RENDERED"

  if model_imported; then
    # A model is on the volume: make sure the server runs (it was held at 0 before the import).
    if [ "$(kc get deployment model-server -o jsonpath='{.spec.replicas}')" = "0" ]; then
      kc scale deployment/model-server --replicas=1
    fi
  else
    warn "no model has been imported yet: keeping model-server at 0 replicas (bash scripts/import_model.sh <file.gguf>)"
    kc scale deployment/model-server --replicas=0
  fi
}

wait_all() {
  local name failed=0
  for name in "${DATASTORES[@]}"; do
    kc rollout status "statefulset/$name" --timeout="$ROLLOUT_TIMEOUT" || { show_problem "$name"; failed=1; }
  done
  while read -r name; do
    if [ "$name" = "model-server" ] && ! model_imported; then
      warn "model-server: skipped (no model imported, 0 replicas)"
      continue
    fi
    log "waiting for deployment/$name"
    kc rollout status "deployment/$name" --timeout="$ROLLOUT_TIMEOUT" || { show_problem "$name"; failed=1; break; }
  done < <(iv_services)
  [ "$failed" -eq 0 ] || die "deploy of tag $TAG failed"

  log "all rollouts finished for tag $TAG"
  kc get deployments,statefulsets -o wide
  kc get pods
}

case "$mode" in
  render)
    sync_files
    render "$OVERLAY" "$TAG"
    ;;
  apply)
    sync_files
    apply_all
    ;;
  wait)
    wait_all
    ;;
  rollback)
    rollback
    ;;
  all)
    sync_files
    apply_all
    wait_all
    ;;
esac
