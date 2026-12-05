#!/usr/bin/env bash
# Merge pull requests only with an approving review and every check green.
#
# Usage: bash scripts/merge_pr.sh <pull request number>...
#        bash scripts/merge_pr.sh 25 26
#
# GitHub enforces branch protection on a private repository only on a paid plan, so this script
# keeps the rule by hand: for each pull request it refuses the merge without an approving review,
# waits (up to 30 minutes) until no check is pending, refuses it when any check did not pass or
# was not skipped, and otherwise makes a merge commit and deletes the branch.
# Needs the GitHub CLI (`gh`), signed in. Exits 1 when any pull request was not merged.
set -euo pipefail
cd "$(dirname "$0")/.."

status=0
for pr in "$@"; do
  approvals=$(gh pr view "$pr" --json latestReviews -q '[.latestReviews[] | select(.state == "APPROVED")] | length' 2>/dev/null || echo 0)
  if [ "${approvals:-0}" -lt 1 ]; then
    echo "PR $pr: no approving review, not merged"
    status=1
    continue
  fi

  out=""
  for _ in $(seq 1 90); do
    out=$(gh pr checks "$pr" 2>/dev/null || true)  # gh exits non-zero while checks are pending or failed
    pending=$(printf '%s\n' "$out" | awk -F'\t' '$2 ~ /pending|queued|in_progress/ {n++} END {print n + 0}')
    [ "$pending" -eq 0 ] && break
    sleep 20
  done

  if [ -z "$out" ]; then
    echo "PR $pr: no checks found, not merged"
    status=1
    continue
  fi
  bad=$(printf '%s\n' "$out" | awk -F'\t' 'NF && $2 != "pass" && $2 != "skipping" {print "  " $1 ": " $2}')
  if [ -n "$bad" ]; then
    echo "PR $pr NOT merged:"
    echo "$bad"
    status=1
    continue
  fi
  if gh pr merge "$pr" --merge --delete-branch; then echo "PR $pr merged"; else status=1; fi
done
exit "$status"
