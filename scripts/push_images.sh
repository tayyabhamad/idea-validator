#!/usr/bin/env bash
# Push the images built by scripts/build_images.sh to the registry.
#
# Usage:
#   bash scripts/push_images.sh <tag>                  push all images
#   bash scripts/push_images.sh <tag> gateway verdict  push only the named ones
#
# The registry is $PUSH_REGISTRY (default localhost:5000, the k3d registry as the Docker daemon
# sees it). The cluster pulls the same images as k3d-registry.localhost:5000/<name>:<tag>.
# ALLOW_MISSING=1 skips an image that was not built, with a warning, instead of stopping.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[ $# -ge 1 ] || die "usage: bash scripts/push_images.sh <tag> [name ...]"
TAG="$1"
shift
require_tag "$TAG"
require_cmd docker

wanted=" $* "
pushed=0

while read -r name _kind _dockerfile _context; do
  if [ $# -gt 0 ] && [[ "$wanted" != *" $name "* ]]; then
    continue
  fi
  image="$PUSH_REGISTRY/$name:$TAG"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    if [ "${ALLOW_MISSING:-0}" = "1" ]; then
      warn "$image was not built: skipping"
      continue
    fi
    die "$image does not exist locally. Run: bash scripts/build_images.sh $TAG"
  fi
  log "pushing $image"
  docker push "$image" < /dev/null
  pushed=$((pushed + 1))
done < <(iv_images)

[ "$pushed" -gt 0 ] || die "nothing was pushed"
log "pushed $pushed image(s) with tag $TAG"

# Evidence for the report: what the registry now holds.
if command -v curl >/dev/null 2>&1; then
  echo "Registry catalog (http://$PUSH_REGISTRY/v2/_catalog):"
  curl -fsS "http://$PUSH_REGISTRY/v2/_catalog" || warn "could not read the registry catalog"
  echo
fi
