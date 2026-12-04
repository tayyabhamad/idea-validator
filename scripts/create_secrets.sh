#!/usr/bin/env bash
# Create or update the Kubernetes Secret "iv-secrets" from the local .env file.
# No secret value is ever printed, logged or written into the repository.
#
# Usage:
#   bash scripts/create_secrets.sh              reads .env at the repository root
#   bash scripts/create_secrets.sh path/to/env  reads another file
#
# Keys read from the file (see .env.example):
#   POSTGRES_PASSWORD   required. Letters, digits and . _ ~ - only, because it is also placed
#                       inside DATABASE_URL (docker-compose builds the same URL from it).
#   JWT_SECRET          required.
#   OPENROUTER_API_KEY  needed for every hosted-model call.
#   GITHUB_TOKEN, PRODUCTHUNT_TOKEN   optional.
# One more key is derived: DATABASE_URL = postgresql://iv:<POSTGRES_PASSWORD>@postgres:5432/iv
#
# Pods read a Secret only when they start. After changing .env:
#   bash scripts/create_secrets.sh && kubectl -n idea-validator rollout restart deployment
set -euo pipefail
set +x   # never trace this script: tracing would print the values
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd kubectl

ENV_FILE="${1:-$REPO_ROOT/.env}"
SECRET_NAME="iv-secrets"
KEYS=(OPENROUTER_API_KEY GITHUB_TOKEN PRODUCTHUNT_TOKEN POSTGRES_PASSWORD JWT_SECRET)

[ -f "$ENV_FILE" ] || die "$ENV_FILE not found. Copy .env.example to .env and fill it in."

# Print the value of one key from the env file. The last assignment wins. Handles `export KEY=`,
# Windows line endings, surrounding quotes and a trailing " # comment" after an unquoted value.
read_value() {
  local key="$1" line value=""
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line#export }"
    case "$line" in
      "$key="*) value="${line#*=}" ;;
    esac
  done < "$ENV_FILE"
  value="${value%"${value##*[![:space:]]}"}"                  # spaces after the value
  case "$value" in
    \"*\") value="${value#\"}"; value="${value%\"}" ;;         # "value"
    \'*\') value="${value#\'}"; value="${value%\'}" ;;         # 'value'
    \"*\"*) value="${value#\"}"; value="${value%%\"*}" ;;      # "value"  # comment
    \'*\'*) value="${value#\'}"; value="${value%%\'*}" ;;      # 'value'  # comment
    *)
      value="${value%%[[:space:]]#*}"                          # value  # comment
      value="${value%"${value##*[![:space:]]}"}"
      ;;
  esac
  printf '%s' "$value"
}

umask 077
workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT

for key in "${KEYS[@]}"; do
  read_value "$key" > "$workdir/$key"
done

is_set() { [ -s "$workdir/$1" ]; }

is_set POSTGRES_PASSWORD || die "POSTGRES_PASSWORD is empty in $ENV_FILE"
is_set JWT_SECRET || die "JWT_SECRET is empty in $ENV_FILE"

if LC_ALL=C grep -q '[^A-Za-z0-9._~-]' "$workdir/POSTGRES_PASSWORD"; then
  die "POSTGRES_PASSWORD may only contain letters, digits and . _ ~ - (it is placed inside DATABASE_URL)"
fi
if grep -qx 'change-me' "$workdir/POSTGRES_PASSWORD"; then
  warn "POSTGRES_PASSWORD still has the placeholder value from .env.example"
fi
if grep -q '^change-me' "$workdir/JWT_SECRET"; then
  warn "JWT_SECRET still has the placeholder value from .env.example"
fi
if [ "$(wc -c < "$workdir/JWT_SECRET")" -lt 32 ]; then
  warn "JWT_SECRET is shorter than 32 characters; use a long random string"
fi
is_set OPENROUTER_API_KEY || warn "OPENROUTER_API_KEY is empty: hosted-model calls will fail"

printf 'postgresql://iv:%s@postgres:5432/iv' "$(cat "$workdir/POSTGRES_PASSWORD")" > "$workdir/DATABASE_URL"

# The namespace may not exist yet on a new cluster (deploy.sh applies the same object later).
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f - >/dev/null

from_files=()
for key in "${KEYS[@]}" DATABASE_URL; do
  from_files+=("--from-file=$key=$workdir/$key")
done

# The manifest is built locally and piped straight to the cluster; it is not shown or saved.
kubectl -n "$NS" create secret generic "$SECRET_NAME" "${from_files[@]}" --dry-run=client -o yaml \
  | kubectl apply -f - >/dev/null

log "secret $SECRET_NAME in namespace $NS is up to date. Keys (values are not shown):"
for key in "${KEYS[@]}" DATABASE_URL; do
  if is_set "$key"; then
    echo "  $key: set"
  else
    echo "  $key: empty"
  fi
done
