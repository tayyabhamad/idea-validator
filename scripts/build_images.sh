#!/usr/bin/env bash
# Build every image listed in scripts/services.txt and tag it <registry>/<name>:<tag>.
#
# Usage:
#   bash scripts/build_images.sh <tag>                  build all images
#   bash scripts/build_images.sh <tag> gateway verdict  build only the named ones
#
# <tag> is the commit SHA (git rev-parse HEAD). "latest" is refused.
# Images are tagged for the registry as the Docker daemon sees it ($PUSH_REGISTRY, default
# localhost:5000); push them with scripts/push_images.sh <tag>.
#
# ALLOW_MISSING=1 skips a listed image whose Dockerfile does not exist yet, with a warning,
# instead of stopping. Use it only while modules are still being written.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[ $# -ge 1 ] || die "usage: bash scripts/build_images.sh <tag> [name ...]"
TAG="$1"
shift
require_tag "$TAG"
require_cmd docker

wanted=" $* "
built=0
skipped=()

cd "$REPO_ROOT"
while read -r name _kind dockerfile context; do
  if [ $# -gt 0 ] && [[ "$wanted" != *" $name "* ]]; then
    continue
  fi
  if [ ! -f "$dockerfile" ]; then
    if [ "${ALLOW_MISSING:-0}" = "1" ]; then
      warn "$dockerfile does not exist yet: skipping $name"
      skipped+=("$name")
      continue
    fi
    die "$dockerfile does not exist (set ALLOW_MISSING=1 to skip images that are not written yet)"
  fi
  image="$PUSH_REGISTRY/$name:$TAG"
  log "building $image (context: $context)"
  # BuildKit is needed for the multi-stage builds and for services/model-server/Dockerfile.dockerignore.
  DOCKER_BUILDKIT=1 docker build \
    --file "$dockerfile" \
    --tag "$image" \
    --label "org.opencontainers.image.revision=$TAG" \
    --label "org.opencontainers.image.title=idea-validator $name" \
    "$context" < /dev/null
  built=$((built + 1))
done < <(iv_images)

[ "$built" -gt 0 ] || die "nothing was built: no image in scripts/services.txt matched"
log "built $built image(s) with tag $TAG"
if [ "${#skipped[@]}" -gt 0 ]; then
  warn "skipped (no Dockerfile yet): ${skipped[*]}"
fi
