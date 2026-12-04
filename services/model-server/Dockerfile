# model-server (M10): llama.cpp serving the fine-tuned scorer.
# Build context is the repository root: docker build -f services/model-server/Dockerfile .
#
# The model file is NOT in this image. It is never committed and never downloaded by the
# container: it is read from a volume mounted at /models, filled by scripts/import_model.sh.
#
# The base tag is pinned to a llama.cpp release (docs/research/01-fine-tuning.md section 6);
# never use the floating ":server" tag.
ARG LLAMA_IMAGE=ghcr.io/ggml-org/llama.cpp:server-v1.1.1

# Stage 1: check the start script, so a broken script fails the build and not the pod.
FROM ${LLAMA_IMAGE} AS check
COPY services/model-server/entrypoint.sh /entrypoint.sh
RUN sh -n /entrypoint.sh && chmod 0555 /entrypoint.sh

# Stage 2: the upstream runtime plus a non-root user and the start script. Nothing is compiled here.
FROM ${LLAMA_IMAGE}
# Security fixes published for the base image's packages since the upstream build (the CI scan
# fails on CRITICAL findings that have a fix).
RUN export DEBIAN_FRONTEND=noninteractive \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
# The upstream image has no USER directive and would run as root.
RUN useradd --uid 10001 --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin app
COPY --from=check /entrypoint.sh /usr/local/bin/entrypoint.sh
# Defaults; the Deployment and docker-compose set them explicitly.
ENV MODEL_PATH=/models/scorer.gguf \
    MODEL_ALIAS=scorer-lora@v1 \
    LLAMA_CTX_SIZE=4096 \
    LLAMA_THREADS=4 \
    HOME=/tmp
USER 10001
EXPOSE 8080
# The upstream HEALTHCHECK (curl /health on port 8080) is inherited and still correct.
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
