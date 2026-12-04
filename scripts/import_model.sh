#!/usr/bin/env bash
# Put the fine-tuned model (one GGUF file) onto the model-store volume and start model-server.
#
# Usage:
#   bash scripts/import_model.sh <path/to/model.gguf>
#
# Why this way: only the tools pod has internet access (NetworkPolicy), so the model cannot be
# downloaded from inside the cluster, and it is far too large for git. This script
#   1. checks that the file is a GGUF file and computes its sha256,
#   2. packs it into a small carrier image (services/model-server/import.Dockerfile) tagged
#      m-<first 12 characters of the sha256> and pushes it to the local registry,
#   3. runs the Job in k8s/jobs/model-import, which copies the file onto the volume,
#   4. records the checksum on the volume claim (scripts/deploy.sh reads it to know that a model
#      is present) and starts or restarts model-server.
# Run scripts/deploy.sh first: the volume claim and the Deployment come from the main deploy.
#
# To make the scorer use this model, set `backend: local` for the scorer (config/models.yaml or
# the SCORER_BACKEND variable) and deploy again.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[ $# -eq 1 ] || die "usage: bash scripts/import_model.sh <path/to/model.gguf>"
MODEL="$1"
[ -f "$MODEL" ] || die "no such file: $MODEL"
require_cmd docker kubectl sha256sum

# A GGUF file starts with the four bytes "GGUF".
magic="$(head -c 4 "$MODEL" | tr -d '\0')"
[ "$magic" = "GGUF" ] || die "$MODEL is not a GGUF file (it does not start with the bytes GGUF)"

kc get pvc model-store >/dev/null 2>&1 \
  || die "the volume claim model-store does not exist. Run: bash scripts/deploy.sh <tag>"
kc get deployment model-server >/dev/null 2>&1 \
  || die "the Deployment model-server does not exist. Run: bash scripts/deploy.sh <tag>"

log "computing the sha256 of $MODEL"
SHA="$(sha256sum "$MODEL" | awk '{ print $1 }')"
TAG="m-${SHA:0:12}"
IMAGE="$PUSH_REGISTRY/model-import:$TAG"
SIZE_MB=$(( $(wc -c < "$MODEL") / 1024 / 1024 ))
log "model: $(basename "$MODEL"), ${SIZE_MB} MiB, sha256 $SHA"

# The build context holds only the model and its checksum.
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
ln "$MODEL" "$STAGE/scorer.gguf" 2>/dev/null || cp "$MODEL" "$STAGE/scorer.gguf"
printf '%s  scorer.gguf\n' "$SHA" > "$STAGE/scorer.gguf.sha256"

log "building and pushing the carrier image $IMAGE"
DOCKER_BUILDKIT=1 docker build \
  --file "$REPO_ROOT/services/model-server/import.Dockerfile" \
  --tag "$IMAGE" \
  "$STAGE"
docker push "$IMAGE"

log "running the import Job"
kc delete job model-import --ignore-not-found --wait=true
render k8s/jobs/model-import "$TAG" | kubectl apply -f -
if ! wait_for_job model-import 900; then
  kc logs job/model-import --tail=50 >&2 || true
  kc describe job model-import | tail -n 20 >&2 || true
  die "the model import failed"
fi
kc logs job/model-import --tail=20 || true

kc annotate pvc model-store "iv-model-sha256=$SHA" "iv-model-file=$(basename "$MODEL")" --overwrite

# model-server is held at 0 replicas until a model exists; a running one must reload the file.
replicas="$(kc get deployment model-server -o jsonpath='{.spec.replicas}')"
if [ "${replicas:-0}" = "0" ]; then
  log "starting model-server"
  kc scale deployment/model-server --replicas=1
else
  log "restarting model-server so it loads the new file"
  kc rollout restart deployment/model-server
fi
kc rollout status deployment/model-server --timeout=600s \
  || die "model-server did not become ready. Look at: kubectl -n $NS logs deploy/model-server"

log "model imported and model-server is ready"
kc get pods -l app=model-server -o wide
echo "The scorer uses this model once its backend is 'local' (config/models.yaml or SCORER_BACKEND)."
