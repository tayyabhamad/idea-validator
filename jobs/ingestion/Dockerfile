# Ingestion job (M6i), run as a CronJob after the scouts.
# Build context is the repository root: docker build -f jobs/ingestion/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY jobs/ingestion/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
# The job is a thin HTTP client that lives in the iv_kb package (architecture section 1).
# Only its two light modules are copied, so the image needs no Postgres, Qdrant or model libraries.
COPY services/kb/src/iv_kb/__init__.py services/kb/src/iv_kb/config.py services/kb/src/iv_kb/ingest_job.py ./iv_kb/
# Fallback copy of the settings; the ConfigMap mounted at /config wins when it is present.
COPY config/kb.yaml ./config/kb.yaml
USER 10001
CMD ["python", "-m", "iv_kb.ingest_job"]
