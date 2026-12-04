#!/usr/bin/env bash
# Smoke test of a deployed system. Requests go through the Ingress, the way a browser does.
#
# Usage:
#   bash scripts/smoke_test.sh
#
# Settings:
#   BASE_URL   address of the Ingress. Default http://localhost:8081 (the k3d port mapping).
#              Jenkins, running on the cluster's Docker network, uses http://k3d-idea-serverlb
#
# Checks, in order (the script stops with exit code 1 at the first failure):
#   1. gateway: GET /api/health and /api/ready
#   2. ui:      GET /health and GET / (the page)
#   3. sign-up: POST /api/auth/register with a throwaway user, POST /api/auth/login,
#               GET /api/profile with the token
#   4. Verdict Engine: POST /verdict with the worked example of the project description, through
#      a port-forward (the engine is not exposed by the Ingress). Expected: GO, BORDERLINE, 70.5
#
# Needs: curl, kubectl (for step 4). The throwaway user stays in the database; its address is
# smoke-<time>-<random>@example.com and its password is random and never printed.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd curl kubectl

BASE_URL="${BASE_URL:-http://localhost:8081}"
BASE_URL="${BASE_URL%/}"
VERDICT_LOCAL_PORT="${VERDICT_LOCAL_PORT:-18000}"

workdir="$(mktemp -d)"
BODY="$workdir/body"
forward_pid=""
cleanup() {
  [ -z "$forward_pid" ] || kill "$forward_pid" 2>/dev/null || true
  rm -rf "$workdir"
}
trap cleanup EXIT

passed=0
ok() { passed=$((passed + 1)); echo "  PASS  $*"; }
fail() { echo "  FAIL  $*" >&2; echo "smoke test FAILED after $passed passed check(s)" >&2; exit 1; }

# http <curl arguments...>: runs curl, stores the response body in $BODY, prints the status code.
# 000 means there was no answer at all (connection refused, timeout).
http() {
  local code
  : > "$BODY"
  code="$(curl -sS -o "$BODY" -w '%{http_code}' --max-time 20 "$@" 2>"$workdir/curl.err")" || code="000"
  printf '%s' "$code"
}

# expect <label> <status> : compares against the expected status ("2xx" accepts 200 to 299).
expect() {
  local label="$1" want="$2" got="$3"
  if [ "$want" = "2xx" ] && [[ "$got" =~ ^2[0-9][0-9]$ ]]; then return 0; fi
  if [ "$want" = "$got" ]; then return 0; fi
  if [ "$got" = "000" ]; then
    fail "$label: no answer ($(head -c 200 "$workdir/curl.err" 2>/dev/null))"
  fi
  # Error bodies are short messages; successful ones are never printed (they can hold a token).
  fail "$label: expected HTTP $want, got $got: $(head -c 300 "$BODY" 2>/dev/null)"
}

# Value of a top-level string field in the JSON body.
json_string() {
  local value
  value="$(sed -n 's/.*"'"$1"'"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$BODY")"
  printf '%s' "${value%%$'\n'*}"
}

body_has() { grep -Eq "$1" "$BODY"; }

echo "Smoke test against $BASE_URL"

# 1. gateway ---------------------------------------------------------------------------------
status="$(http "$BASE_URL/api/health")"
expect "gateway /api/health" 200 "$status"
body_has '"service"[[:space:]]*:[[:space:]]*"gateway"' || fail "gateway /api/health was not answered by the gateway: $(head -c 200 "$BODY")"
ok "gateway is alive (GET /api/health, answered by the gateway)"

status="$(http "$BASE_URL/api/ready")"
expect "gateway /api/ready" 200 "$status"
ok "gateway is ready (GET /api/ready)"

# 2. ui --------------------------------------------------------------------------------------
status="$(http "$BASE_URL/health")"
expect "ui /health" 200 "$status"
ok "ui is alive (GET /health)"

status="$(http "$BASE_URL/")"
expect "ui /" 200 "$status"
body_has '<html|<!doctype html|<!DOCTYPE html' || fail "ui / did not return an HTML page"
ok "ui serves the page (GET /)"

# 3. throwaway user --------------------------------------------------------------------------
email="smoke-$(date +%s)-${RANDOM}@example.com"
password="Sm0ke-$(date +%s)-${RANDOM}${RANDOM}-x"
credentials="$workdir/credentials.json"
printf '{"email":"%s","password":"%s"}' "$email" "$password" > "$credentials"

status="$(http -X POST -H 'Content-Type: application/json' --data-binary "@$credentials" "$BASE_URL/api/auth/register")"
expect "register" 2xx "$status"
[ -n "$(json_string token)" ] || fail "register: the answer has no token"
ok "registered $email (POST /api/auth/register)"

status="$(http -X POST -H 'Content-Type: application/json' --data-binary "@$credentials" "$BASE_URL/api/auth/login")"
expect "login" 2xx "$status"
token="$(json_string token)"
user_id="$(json_string user_id)"
[ -n "$token" ] || fail "login: the answer has no token"
ok "logged in (POST /api/auth/login)"

status="$(http -H "Authorization: Bearer $token" "$BASE_URL/api/profile")"
expect "profile" 200 "$status"
if [ -n "$user_id" ]; then
  body_has "\"user_id\"[[:space:]]*:[[:space:]]*\"$user_id\"" || fail "profile: the profile belongs to another user"
fi
ok "read the profile with the token (GET /api/profile)"

status="$(http "$BASE_URL/api/profile")"
case "$status" in
  401|403) ok "the profile is refused without a token (HTTP $status)" ;;
  *) fail "profile without a token: expected HTTP 401 or 403, got $status" ;;
esac

# 4. Verdict Engine worked example -----------------------------------------------------------
cat > "$workdir/verdict.json" <<'JSON'
{
  "idea_id": "smoke_idea",
  "version": 1,
  "run_id": "smoke_run",
  "profile": {"user_id": "smoke_user", "goal": "portfolio", "hours_per_week": 10, "weeks_available": 12, "team_size": 2},
  "scores": [
    {"dimension": "demand_pain", "score": 3.5, "confidence": 0.8, "evidence_ids": ["card_a#c0"]},
    {"dimension": "competition", "score": 2.0, "confidence": 0.8, "evidence_ids": ["card_b#c0"]},
    {"dimension": "differentiation", "score": 3.0, "confidence": 0.8, "evidence_ids": ["card_c#c0"]},
    {"dimension": "feasibility", "score": 4.0, "confidence": 0.8, "evidence_ids": ["card_d#c0"]},
    {"dimension": "risk", "score": 3.5, "confidence": 0.8, "evidence_ids": ["card_e#c0"]},
    {"dimension": "learning", "score": 4.5, "confidence": 0.8, "evidence_ids": ["card_f#c0"]}
  ],
  "facts": {"n_sources": 5, "n_platforms": 2, "effort_hours": 100}
}
JSON

kubectl -n "$NS" port-forward service/verdict "$VERDICT_LOCAL_PORT:8000" >"$workdir/forward.log" 2>&1 &
forward_pid=$!
verdict_url="http://127.0.0.1:$VERDICT_LOCAL_PORT"
status="000"
for _ in $(seq 1 20); do
  kill -0 "$forward_pid" 2>/dev/null || fail "port-forward to service/verdict stopped: $(head -c 300 "$workdir/forward.log")"
  status="$(http "$verdict_url/health")"
  [ "$status" = "200" ] && break
  sleep 1
done
expect "verdict /health (port-forward)" 200 "$status"

status="$(http -X POST -H 'Content-Type: application/json' --data-binary "@$workdir/verdict.json" "$verdict_url/verdict")"
expect "verdict worked example" 200 "$status"
body_has '"verdict"[[:space:]]*:[[:space:]]*"GO"' || fail "verdict worked example: verdict is not GO: $(head -c 300 "$BODY")"
body_has '"stability"[[:space:]]*:[[:space:]]*"BORDERLINE"' || fail "verdict worked example: stability is not BORDERLINE"
body_has '"score"[[:space:]]*:[[:space:]]*70\.5[,}[:space:]]' || fail "verdict worked example: score is not 70.5"
ok "Verdict Engine worked example: GO, BORDERLINE, 70.5 (POST /verdict)"

echo "smoke test PASSED: $passed checks"
