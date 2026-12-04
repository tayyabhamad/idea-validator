# Build context is the repository root: docker build -f services/validators/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY services/validators/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
COPY services/validators/src/ ./
# Fallback copies under /app. A file mounted at /config, /rubrics or /prompts wins; a file the
# mount does not have is read from here (iv_validators.config.find_file).
COPY config/validators.yaml config/effort.yaml config/risk_rules.yaml ./config/
COPY rubrics/ ./rubrics/
COPY prompts/validators/ ./prompts/validators/
USER 10001
EXPOSE 8000
CMD ["uvicorn", "iv_validators.main:app", "--host", "0.0.0.0", "--port", "8000"]
