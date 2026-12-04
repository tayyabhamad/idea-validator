#!/usr/bin/env bash
# Show a rolling update and then a rollback of one Deployment. The output is meant for screenshots.
#
# Usage:
#   bash scripts/rollout_demo.sh <new-tag>               uses the verdict Deployment
#   bash scripts/rollout_demo.sh <new-tag> <deployment>  another service from scripts/services.txt
#
# <new-tag> must already be in the registry and differ from the tag that is running. To get a
# second tag of the same code:
#   bash scripts/build_images.sh demo-2 verdict && bash scripts/push_images.sh demo-2 verdict
#
# What it does:
#   1. shows the running image and the rollout history
#   2. kubectl set image ... (RollingUpdate, maxUnavailable 0: the old pod serves until the new one is ready)
#   3. shows the rollout, the two ReplicaSets and the new history entry
#   4. kubectl rollout undo, and shows that the first image is back
# The cluster ends in the state it started in.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[ $# -ge 1 ] && [ $# -le 2 ] || die "usage: bash scripts/rollout_demo.sh <new-tag> [deployment]"
TAG="$1"
NAME="${2:-verdict}"
require_tag "$TAG"
require_cmd kubectl

iv_services | awk -v name="$NAME" '$1 == name { found = 1 } END { exit !found }' \
  || die "'$NAME' is not a service in scripts/services.txt"

NEW_IMAGE="$PULL_REGISTRY/$NAME:$TAG"
current_image() { kc get deployment "$NAME" -o jsonpath='{.spec.template.spec.containers[0].image}'; }
OLD_IMAGE="$(current_image)"
APP_LABEL="$(kc get deployment "$NAME" -o jsonpath='{.spec.selector.matchLabels.app}')"

[ "$OLD_IMAGE" != "$NEW_IMAGE" ] || die "$NAME already runs $NEW_IMAGE: choose a different tag"

# The tag has to exist, or the new pod would only sit in ImagePullBackOff.
if command -v curl >/dev/null 2>&1 && tags="$(curl -fsS "http://$PUSH_REGISTRY/v2/$NAME/tags/list" 2>/dev/null)"; then
  [[ "$tags" == *"\"$TAG\""* ]] || die "tag $TAG of $NAME is not in the registry. Run: bash scripts/build_images.sh $TAG $NAME && bash scripts/push_images.sh $TAG $NAME"
else
  warn "could not ask the registry at $PUSH_REGISTRY whether $NAME:$TAG exists; continuing"
fi

step() { echo; echo "=== $* ==="; }
show() { echo "\$ $*"; "$@"; }

step "1. Before: running image and rollout history"
echo "image: $OLD_IMAGE"
show kubectl -n "$NS" rollout history "deployment/$NAME"

step "2. Rolling update to $NEW_IMAGE"
show kubectl -n "$NS" set image "deployment/$NAME" "$NAME=$NEW_IMAGE"
kc annotate "deployment/$NAME" kubernetes.io/change-cause="rollout demo: image tag $TAG" --overwrite >/dev/null
show kubectl -n "$NS" rollout status "deployment/$NAME" --timeout=300s

step "3. After the update: ReplicaSets, pods, history"
show kubectl -n "$NS" get replicasets -l "app=$APP_LABEL" -o wide
show kubectl -n "$NS" get pods -l "app=$APP_LABEL" -o wide
echo "image: $(current_image)"
show kubectl -n "$NS" rollout history "deployment/$NAME"

step "4. Rollback"
show kubectl -n "$NS" rollout undo "deployment/$NAME"
show kubectl -n "$NS" rollout status "deployment/$NAME" --timeout=300s
show kubectl -n "$NS" get replicasets -l "app=$APP_LABEL" -o wide
show kubectl -n "$NS" rollout history "deployment/$NAME"

FINAL_IMAGE="$(current_image)"
echo
echo "image: $FINAL_IMAGE"
[ "$FINAL_IMAGE" = "$OLD_IMAGE" ] || die "after the rollback the image is $FINAL_IMAGE, expected $OLD_IMAGE"
echo "Rollback complete: $NAME is back on $OLD_IMAGE"
