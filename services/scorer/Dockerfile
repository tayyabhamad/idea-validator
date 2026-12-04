# Build context is the repository root: docker build -f services/scorer/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY services/scorer/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
COPY services/scorer/src/ ./
# Fallback copies under /app. A file mounted at /config, /rubrics or /prompts wins; a file the
# mount does not have is read from here (iv_scorer.config.find_file).
COPY config/models.yaml ./config/models.yaml
COPY rubrics/ ./rubrics/
COPY prompts/scorer/ ./prompts/scorer/
USER 10001
EXPOSE 8000
CMD ["uvicorn", "iv_scorer.main:app", "--host", "0.0.0.0", "--port", "8000"]
