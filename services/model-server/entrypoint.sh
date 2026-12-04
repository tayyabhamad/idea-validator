#!/bin/sh
# Starts llama-server for the fine-tuned scorer.
#
# Usage (the image's ENTRYPOINT; extra arguments are passed on to llama-server):
#   entrypoint.sh [llama-server options]
#
# Environment:
#   MODEL_PATH       GGUF file to serve                       (default /models/scorer.gguf)
#   MODEL_ALIAS      model name reported to clients           (default scorer-lora@v1)
#   LLAMA_CTX_SIZE   context window in tokens                 (default 4096)
#   LLAMA_THREADS    CPU threads; keep equal to the CPU limit (default 4)
#
# The model is read from a mounted volume. This script never downloads anything.
set -eu

MODEL_PATH="${MODEL_PATH:-/models/scorer.gguf}"

if [ ! -r "$MODEL_PATH" ]; then
  echo "model-server: no readable model file at $MODEL_PATH." >&2
  echo "model-server: load one with scripts/import_model.sh (Kubernetes) or mount a folder at /models (docker compose)." >&2
  exit 64
fi

# --host/--port   explicit, because the binary's own defaults are 127.0.0.1 and a port that has changed between releases
# --parallel 1    one slot: one request at a time, the whole context for it
# --cache-ram 0   no prompt cache (the default is 8192 MiB, more than the pod may use)
# --no-webui      API only
# --metrics       Prometheus metrics at /metrics
exec /app/llama-server \
  --model "$MODEL_PATH" \
  --alias "${MODEL_ALIAS:-scorer-lora@v1}" \
  --host 0.0.0.0 \
  --port 8080 \
  --ctx-size "${LLAMA_CTX_SIZE:-4096}" \
  --parallel 1 \
  --cache-ram 0 \
  --threads "${LLAMA_THREADS:-4}" \
  --no-webui \
  --metrics \
  "$@"
