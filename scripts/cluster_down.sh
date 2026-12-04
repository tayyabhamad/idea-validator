#!/usr/bin/env bash
# Delete the local k3d cluster. Everything in it is lost, including the database, the vector
# store and the imported model (their volumes live inside the cluster).
#
# Usage:
#   bash scripts/cluster_down.sh --yes               delete the cluster, keep the registry and its images
#   bash scripts/cluster_down.sh --yes --registry    delete the registry too
#
# Without --yes the script only says what it would delete.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

confirmed=0
delete_registry=0
for arg in "$@"; do
  case "$arg" in
    --yes) confirmed=1 ;;
    --registry) delete_registry=1 ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument: $arg" ;;
  esac
done

require_cmd k3d

if [ "$confirmed" -ne 1 ]; then
  echo "This would delete the k3d cluster '$CLUSTER' and all data stored in it."
  [ "$delete_registry" -eq 1 ] && echo "It would also delete the registry k3d-registry.localhost and every image in it."
  echo "Run again with --yes to do it."
  exit 1
fi

log "deleting cluster $CLUSTER"
k3d cluster delete "$CLUSTER"

if [ "$delete_registry" -eq 1 ]; then
  log "deleting registry k3d-registry.localhost"
  k3d registry delete k3d-registry.localhost
else
  log "registry kept (add --registry to delete it)"
fi
