#!/usr/bin/env bash
# Build and start Jenkins for this project, next to the k3d cluster (run it in WSL).
#
# Usage:
#   REPO_URL=https://github.com/<owner>/<repo>.git bash jenkins/start.sh
#   bash jenkins/start.sh --down          stop and remove the container (the jenkins_home volume stays)
#
# Settings (environment variables):
#   REPO_URL                 required: the https address of the repository the job builds
#   GIT_USERNAME, GIT_TOKEN  only for a private repository: an account name and a token that can
#                            read it. Set them in the shell for this one command; never in a file
#                            of the repository.
#   JENKINS_ADMIN_PASSWORD   optional: password of the user "admin". Without it a random one is
#                            generated once and kept in the secrets folder.
#   JENKINS_SECRETS_DIR      where the secret files live (default $HOME/jenkins-secrets, outside
#                            the repository)
#   CLUSTER                  k3d cluster name (default idea)
#   JENKINS_PORT             port of the web UI on this machine (default 8080; set another one
#                            when something else already listens on 8080)
#
# What it does:
#   1. writes the cluster's kubeconfig into the secrets folder, with the server address that
#      works inside the k3d network (https://k3d-<cluster>-serverlb:6443),
#   2. writes the admin password and the optional repository token there as files,
#   3. builds the image (jenkins/Dockerfile) and starts the container (jenkins/docker-compose.yml)
#      with the host's Docker socket and the secrets folder mounted read-only,
#   4. waits until Jenkins answers and checks that it can reach the cluster.
# Nothing secret is printed, and nothing secret is written inside the repository.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLUSTER="${CLUSTER:-idea}"
SECRETS_DIR="${JENKINS_SECRETS_DIR:-$HOME/jenkins-secrets}"
JENKINS_PORT="${JENKINS_PORT:-8080}"
COMPOSE=(docker compose -f "$HERE/docker-compose.yml")

log() { printf '%s\n' "==> $*" >&2; }
die() { printf '%s\n' "ERROR: $*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || die "'docker' is not installed or not on PATH"
docker compose version >/dev/null 2>&1 || die "the Docker Compose plugin is needed (docker compose)"

if [ "${1:-}" = "--down" ]; then
  # The compose file insists on these three; their values do not matter for "down".
  DOCKER_GID=0 REPO_URL=unused JENKINS_SECRETS_DIR="$SECRETS_DIR" "${COMPOSE[@]}" down
  log "Jenkins stopped. Its data is kept in the volume idea-jenkins_jenkins_home."
  exit 0
fi
[ $# -eq 0 ] || die "usage: REPO_URL=https://... bash jenkins/start.sh   (or: bash jenkins/start.sh --down)"

command -v k3d >/dev/null 2>&1 || die "'k3d' is not installed or not on PATH"
[ -n "${REPO_URL:-}" ] || die "set REPO_URL, for example: REPO_URL=https://github.com/<owner>/<repo>.git bash jenkins/start.sh"
[[ "$REPO_URL" =~ ^https://[^@[:space:]]+$ ]] \
  || die "REPO_URL must be an https address without a user name or token in it (use GIT_USERNAME and GIT_TOKEN)"

NETWORK="k3d-$CLUSTER"
docker network inspect "$NETWORK" >/dev/null 2>&1 \
  || die "the Docker network $NETWORK does not exist: start the cluster first (bash scripts/cluster_up.sh)"
[ -S /var/run/docker.sock ] || die "/var/run/docker.sock not found: run this inside WSL, where the Docker daemon runs"

# --- the secrets folder -------------------------------------------------------------------
case "$SECRETS_DIR" in
  "$(cd "$HERE/.." && pwd)"/*) die "JENKINS_SECRETS_DIR must be outside the repository" ;;
esac
umask 077
mkdir -p "$SECRETS_DIR"

log "writing the kubeconfig for Jenkins"
k3d kubeconfig get "$CLUSTER" \
  | sed -E "s#server: https://[^ ]+#server: https://k3d-${CLUSTER}-serverlb:6443#" \
  > "$SECRETS_DIR/kubeconfig"
[ -s "$SECRETS_DIR/kubeconfig" ] || die "k3d returned no kubeconfig for cluster $CLUSTER"

if [ -n "${JENKINS_ADMIN_PASSWORD:-}" ]; then
  printf '%s' "$JENKINS_ADMIN_PASSWORD" > "$SECRETS_DIR/JENKINS_ADMIN_PASSWORD"
elif [ ! -s "$SECRETS_DIR/JENKINS_ADMIN_PASSWORD" ]; then
  log "generating a password for the Jenkins user admin"
  head -c 18 /dev/urandom | base64 | tr -d '\n=+/' > "$SECRETS_DIR/JENKINS_ADMIN_PASSWORD"
fi

if [ -n "${GIT_TOKEN:-}" ]; then
  [ -n "${GIT_USERNAME:-}" ] || die "GIT_TOKEN is set, so GIT_USERNAME is needed as well"
  printf '%s' "$GIT_USERNAME" > "$SECRETS_DIR/GIT_USERNAME"
  printf '%s' "$GIT_TOKEN" > "$SECRETS_DIR/GIT_TOKEN"
  GIT_PRIVATE=true
else
  # The credential must exist for the configuration to load; it is not used for a public repository.
  printf 'unused' > "$SECRETS_DIR/GIT_USERNAME"
  printf 'unused' > "$SECRETS_DIR/GIT_TOKEN"
  GIT_PRIVATE=false
fi

# The container runs as user 1000. When this user has another id, the files have to be
# readable for others on this machine, or Jenkins cannot read them through the mount.
if [ "$(id -u)" = "1000" ]; then
  chmod 700 "$SECRETS_DIR"
  chmod 600 "$SECRETS_DIR"/*
else
  printf '%s\n' "WARNING: you are not user 1000, so $SECRETS_DIR is made readable for other users of this machine" >&2
  chmod 755 "$SECRETS_DIR"
  chmod 644 "$SECRETS_DIR"/*
fi

# --- build and start ----------------------------------------------------------------------
DOCKER_GID="$(stat -c '%g' /var/run/docker.sock)"
export DOCKER_GID REPO_URL GIT_PRIVATE JENKINS_PORT
export JENKINS_SECRETS_DIR="$SECRETS_DIR"
export K3D_NETWORK="$NETWORK"

log "building the image and starting the container"
# --force-recreate: Jenkins reads the secret files only when it starts, so a new kubeconfig
# (after the cluster was created again) needs a new container. Its data is in the volume.
"${COMPOSE[@]}" up -d --build --force-recreate

log "waiting for Jenkins to answer on http://localhost:$JENKINS_PORT (first start takes a minute or two)"
ready=0
for _ in $(seq 1 60); do
  if docker exec jenkins curl -fsS -o /dev/null http://localhost:8080/login 2>/dev/null; then
    ready=1
    break
  fi
  sleep 5
done
[ "$ready" -eq 1 ] || die "Jenkins did not answer in 5 minutes. Look at: docker logs jenkins"

log "checking that Jenkins can reach the cluster and the Docker daemon"
docker exec jenkins kubectl --kubeconfig /run/secrets/kubeconfig get nodes \
  || die "Jenkins cannot reach the cluster API at https://k3d-${CLUSTER}-serverlb:6443"
docker exec jenkins docker version --format 'docker server {{.Server.Version}}' \
  || die "Jenkins cannot use the Docker socket (group $DOCKER_GID)"

cat >&2 <<EOF

Jenkins is running:  http://localhost:$JENKINS_PORT
  user:      admin
  password:  in the file $SECRETS_DIR/JENKINS_ADMIN_PASSWORD
  job:       idea-validator  (repository: $REPO_URL)

Start the first build by hand ("Build Now"): the pollSCM and nightly triggers written in the
Jenkinsfile are registered by the first run. "Build with Parameters" appears after that run.
EOF
