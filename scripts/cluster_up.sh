#!/usr/bin/env bash
# Create the local registry and the k3d cluster, then wait until the cluster is usable.
#
# Usage:
#   bash scripts/cluster_up.sh
#
# Safe to run again: an existing registry or cluster is kept as it is.
# Needs: docker, k3d (v5.9.0), kubectl (1.34 to 1.36). Run it inside WSL, not from Windows.
# Afterwards: bash scripts/create_secrets.sh, then build, push and deploy.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd docker k3d kubectl

REGISTRY_NAME="k3d-registry.localhost"
REGISTRY_PORT="${PUSH_REGISTRY##*:}"

# True when the first column of a `k3d ... list` table contains the name.
listed() {
  awk -v name="$1" 'NR > 1 && $1 == name { found = 1 } END { exit !found }'
}

if k3d registry list 2>/dev/null | listed "$REGISTRY_NAME"; then
  log "registry $REGISTRY_NAME already exists"
else
  log "creating registry $REGISTRY_NAME on port $REGISTRY_PORT"
  k3d registry create registry.localhost --port "$REGISTRY_PORT"
fi

if k3d cluster list 2>/dev/null | listed "$CLUSTER"; then
  log "cluster $CLUSTER already exists; starting it in case it was stopped"
  k3d cluster start "$CLUSTER"
else
  log "creating cluster $CLUSTER from k8s/k3d/cluster.yaml"
  k3d cluster create --config "$REPO_ROOT/k8s/k3d/cluster.yaml"
fi

log "waiting for the node"
kubectl wait --for=condition=Ready node --all --timeout=180s

# Traefik's long-stream setting. k3s installs Traefik from a Helm chart a little after the API
# is up; this object is read by that installer, so it can be applied before Traefik exists.
log "applying the Traefik settings for Server-Sent Events"
kubectl apply -f "$REPO_ROOT/k8s/k3d/traefik-config.yaml"

wait_for_deployment() {
  local name="$1" tries=0
  until kubectl -n kube-system get deployment "$name" >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -le 60 ] || die "deployment $name did not appear in kube-system within 5 minutes"
    sleep 5
  done
  kubectl -n kube-system rollout status "deployment/$name" --timeout=300s
}

log "waiting for the packaged components (CoreDNS, Traefik, metrics-server)"
wait_for_deployment coredns
wait_for_deployment traefik
wait_for_deployment metrics-server

log "cluster is ready"
kubectl get nodes -o wide
kubectl get ingressclass
kubectl get storageclass
echo
echo "Registry:   push to ${PUSH_REGISTRY}/<name>:<tag>, the cluster pulls ${PULL_REGISTRY}/<name>:<tag>"
echo "Ingress:    http://localhost:8081  (after deploy)"
echo "Next:       bash scripts/create_secrets.sh"
