#!/usr/bin/env bash
# Shared helpers for the scripts in this folder. Not run on its own:
#   source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
#
# Settings (override with environment variables):
#   NS             Kubernetes namespace                        (idea-validator)
#   CLUSTER        k3d cluster name                            (idea)
#   PUSH_REGISTRY  registry as the Docker daemon sees it       (localhost:5000)
#   PULL_REGISTRY  the same registry as the cluster sees it    (k3d-registry.localhost:5000)
#   OVERLAY        kustomize overlay to deploy                 (k8s/overlays/local)

NS="${NS:-idea-validator}"
CLUSTER="${CLUSTER:-idea}"
PUSH_REGISTRY="${PUSH_REGISTRY:-localhost:5000}"
PULL_REGISTRY="${PULL_REGISTRY:-k3d-registry.localhost:5000}"
OVERLAY="${OVERLAY:-k8s/overlays/local}"

# The tag written in the manifests. deploy.sh replaces it with the commit SHA.
TAG_PLACEHOLDER="IMAGE_TAG_PLACEHOLDER"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICES_FILE="$REPO_ROOT/scripts/services.txt"

log()  { printf '%s\n' "==> $*" >&2; }
warn() { printf '%s\n' "WARNING: $*" >&2; }
die()  { printf '%s\n' "ERROR: $*" >&2; exit 1; }

require_cmd() {
  local cmd
  for cmd in "$@"; do
    command -v "$cmd" >/dev/null 2>&1 || die "'$cmd' is not installed or not on PATH"
  done
}

# Rows of scripts/services.txt without comments, blank lines or Windows line endings:
#   name kind dockerfile context
iv_images() {
  tr -d '\r' < "$SERVICES_FILE" | sed -e 's/#.*$//' | awk 'NF >= 4 { print $1, $2, $3, $4 }'
}

# Names of the long-running services (each has a Deployment and a Service).
iv_services() {
  iv_images | awk '$2 == "service" { print $1 }'
}

# A tag must be given, must be a legal image tag, and must never be "latest".
require_tag() {
  local tag="${1:-}"
  [ -n "$tag" ] || die "an image tag is required (use the commit SHA: git rev-parse HEAD)"
  [ "$tag" != "latest" ] || die "refusing the tag 'latest': images are tagged by commit SHA"
  [[ "$tag" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || die "'$tag' is not a valid image tag"
}

# Print the manifests of one kustomize directory with the image tag filled in.
render() {
  local dir="$1" tag="$2"
  kubectl kustomize "$REPO_ROOT/$dir" | sed "s/${TAG_PLACEHOLDER}/${tag}/g"
}

kc() { kubectl -n "$NS" "$@"; }

# Wait until a Job has finished. Returns 0 when it completed, 1 when it failed or the time ran out.
#   wait_for_job <job-name> <timeout-seconds>
wait_for_job() {
  local job="$1" timeout="$2" deadline conditions
  deadline=$((SECONDS + timeout))
  while :; do
    conditions="$(kc get job "$job" -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type}{" "}{end}' 2>/dev/null || true)"
    case " $conditions " in
      *" Complete "*) return 0 ;;
      *" Failed "*) warn "job $job failed"; return 1 ;;
    esac
    if [ "$SECONDS" -ge "$deadline" ]; then
      warn "job $job did not finish within ${timeout}s"
      return 1
    fi
    sleep 5
  done
}
