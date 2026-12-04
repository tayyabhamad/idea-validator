#!/usr/bin/env bash
# Show the NetworkPolicy at work: a request to the internet fails from a pod that is not the
# tool layer and succeeds from the tools pod. The output is meant for a screenshot.
#
# Usage:
#   bash scripts/netpol_test.sh                      uses https://example.com
#   bash scripts/netpol_test.sh https://some.site    another external address
#
# Settings:
#   BLOCKED_DEPLOYMENT   the pod without internet to test from (default gateway)
#
# Four checks; the script exits 0 only when all four give the expected result:
#   A. DNS works from the blocked pod (so a failure in B is the connection, not name lookup)
#   B. the blocked pod cannot reach the external address        -> expected: FAILED (timeout)
#   C. the tools pod (label app=tool-layer) can reach it        -> expected: HTTP status
#   D. the blocked pod can still call a service in the namespace -> expected: HTTP 200
#
# For a before/after pair of screenshots: delete the policies, run this (B then "succeeds", so
# the script reports a failure), deploy again to restore them, run it again:
#   kubectl -n idea-validator delete networkpolicy --all
#   bash scripts/deploy.sh <tag>
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd kubectl

URL="${1:-https://example.com}"
BLOCKED="${BLOCKED_DEPLOYMENT:-gateway}"
HOST="${URL#*://}"
HOST="${HOST%%/*}"
HOST="${HOST%%:*}"

# The service images are slim Python images without curl, so the probe is Python itself.
PROBE='
import sys, urllib.request, urllib.error
try:
    with urllib.request.urlopen(sys.argv[1], timeout=8) as response:
        print("HTTP", response.status)
except urllib.error.HTTPError as error:      # an HTTP answer still proves the network path
    print("HTTP", error.code)
except Exception as error:
    print("FAILED:", type(error).__name__, error)
    sys.exit(1)
'
DNS_PROBE='
import socket, sys
try:
    print("resolved to", sorted({item[4][0] for item in socket.getaddrinfo(sys.argv[1], 443)})[0])
except Exception as error:
    print("FAILED:", type(error).__name__, error)
    sys.exit(1)
'

failures=0
# check <label> <expected: pass|fail> <deployment> <python code> <argument>
check() {
  local label="$1" expected="$2" deployment="$3" code="$4" argument="$5" result=pass
  echo
  echo "--- $label"
  echo "    kubectl -n $NS exec deploy/$deployment -- python -c <probe> $argument"
  kc exec "deploy/$deployment" -- python -c "$code" "$argument" 2>&1 | sed 's/^/    /' || result=fail
  if [ "$result" = "$expected" ]; then
    echo "    => as expected"
  else
    echo "    => NOT as expected (wanted: $expected, got: $result)"
    failures=$((failures + 1))
  fi
}

echo "NetworkPolicies in namespace $NS:"
kc get networkpolicy
echo
echo "Pods and their app label (only app=tool-layer may reach the internet):"
kc get pods -L app --field-selector=status.phase=Running

check "A. DNS lookup of $HOST from $BLOCKED (allowed for every pod)" pass "$BLOCKED" "$DNS_PROBE" "$HOST"
check "B. $URL from $BLOCKED (not the tool layer): must be blocked" fail "$BLOCKED" "$PROBE" "$URL"
check "C. $URL from tools (app=tool-layer): must work" pass tools "$PROBE" "$URL"
check "D. http://tools:8000/health from $BLOCKED (inside the namespace): must work" pass "$BLOCKED" "$PROBE" "http://tools:8000/health"

echo
if [ "$failures" -eq 0 ]; then
  echo "NetworkPolicy test PASSED: only the tool layer reaches the internet."
else
  echo "NetworkPolicy test FAILED: $failures check(s) were not as expected."
  exit 1
fi
