#!/usr/bin/env bash
# Record what the pods really use (kubectl top), so the PROVISIONAL requests and limits in
# k8s/overlays/local/kustomization.yaml can be replaced with measured values.
#
# Usage:
#   bash scripts/measure_resources.sh                      5 samples, 15 seconds apart
#   bash scripts/measure_resources.sh <samples> <seconds>  for example: 20 15 (five minutes)
#
# Run it while the system is doing real work (a Validate and a Discover run), not while idle.
# Output: k8s/measurements/resources-<UTC time>.txt with
#   - node usage, every sample of `kubectl top pods --containers`,
#   - the peak CPU and memory of each container over the samples,
#   - the requests and limits currently configured, for comparison.
# Rule of thumb when editing the overlay: request = typical use, memory limit = peak plus about
# 50 percent, and keep the gateway's CPU request close to its real use (the HPA scales on it).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

SAMPLES="${1:-5}"
INTERVAL="${2:-15}"
[[ "$SAMPLES" =~ ^[1-9][0-9]*$ ]] || die "samples must be a positive whole number"
[[ "$INTERVAL" =~ ^[1-9][0-9]*$ ]] || die "seconds must be a positive whole number"
require_cmd kubectl

OUT_DIR="$REPO_ROOT/k8s/measurements"
mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/resources-$(date -u +%Y%m%dT%H%M%SZ).txt"
raw="$(mktemp)"
trap 'rm -f "$raw"' EXIT

kc top pods --containers >/dev/null 2>&1 \
  || die "kubectl top is not answering yet (metrics-server needs about a minute after the cluster starts)"

{
  echo "# Resource measurement, namespace $NS"
  echo "# taken: $(date -u +%Y-%m-%dT%H:%M:%SZ)   samples: $SAMPLES   interval: ${INTERVAL}s"
  echo
  echo "## kubectl top nodes"
  kubectl top nodes
  echo
} > "$OUT"

for i in $(seq 1 "$SAMPLES"); do
  log "sample $i of $SAMPLES"
  {
    echo "## sample $i  $(date -u +%H:%M:%SZ)  kubectl top pods --containers"
    kc top pods --containers | tee -a "$raw"
    echo
  } >> "$OUT"
  [ "$i" -eq "$SAMPLES" ] || sleep "$INTERVAL"
done

{
  echo "## peak per container over $SAMPLES sample(s)"
  printf '%-16s %12s %14s\n' "CONTAINER" "CPU(m)" "MEMORY(Mi)"
  # columns of `kubectl top pods --containers`: POD NAME CPU(cores) MEMORY(bytes)
  awk '
    $1 == "POD" { next }
    NF >= 4 {
      cpu = $3; sub(/m$/, "", cpu)
      mem = $4; sub(/Mi$/, "", mem)
      if (cpu + 0 > peak_cpu[$2]) peak_cpu[$2] = cpu + 0
      if (mem + 0 > peak_mem[$2]) peak_mem[$2] = mem + 0
      seen[$2] = 1
    }
    END { for (name in seen) printf "%-16s %12d %14d\n", name, peak_cpu[name], peak_mem[name] }
  ' "$raw" | sort
  echo
  echo "## configured now (requests and limits per pod)"
  kc get pods -o custom-columns='POD:.metadata.name,CPU_REQ:.spec.containers[*].resources.requests.cpu,CPU_LIM:.spec.containers[*].resources.limits.cpu,MEM_REQ:.spec.containers[*].resources.requests.memory,MEM_LIM:.spec.containers[*].resources.limits.memory'
} >> "$OUT"

log "written: $OUT"
sed -n '/^## peak/,$p' "$OUT"
