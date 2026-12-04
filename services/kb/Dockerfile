# Build context is the repository root: docker build -f services/kb/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY services/kb/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
# Download the three fastembed models named in config/kb.yaml at build time, so the pod needs no internet.
COPY libs/common/ivcommon /src/ivcommon
COPY services/kb/src/ /src/
COPY config/kb.yaml /src/config/kb.yaml
ENV FASTEMBED_CACHE_PATH=/models
RUN PYTHONPATH=/install/lib/python3.12/site-packages:/src python -m iv_kb.embed

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# HF_HUB_OFFLINE makes fastembed read the baked-in models only and never call Hugging Face.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
COPY --from=build /install /usr/local
COPY --from=build --chown=10001:10001 /models /models
COPY libs/common/ivcommon ./ivcommon
COPY services/kb/src/ ./
# Fallback copy of the settings; the ConfigMap mounted at /config wins when it is present.
COPY config/kb.yaml ./config/kb.yaml
USER 10001
EXPOSE 8000
CMD ["uvicorn", "iv_kb.main:app", "--host", "0.0.0.0", "--port", "8000"]
