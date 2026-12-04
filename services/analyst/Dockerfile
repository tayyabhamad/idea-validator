# Build context is the repository root: docker build -f services/analyst/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY services/analyst/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
COPY services/analyst/src/ ./
# Defaults baked in. Files mounted at /config and /prompts take precedence over these.
COPY config/analyst.yaml ./config/analyst.yaml
COPY prompts/analyst ./prompts/analyst
USER 10001
EXPOSE 8000
CMD ["uvicorn", "iv_analyst.main:app", "--host", "0.0.0.0", "--port", "8000"]
