# Build context is the repository root: docker build -f services/profile/Dockerfile .
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY services/profile/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
COPY services/profile/src/ ./
# Migrations run at start-up, or from an init container: `alembic upgrade head` (working directory /app).
COPY services/profile/alembic.ini ./alembic.ini
COPY services/profile/migrations ./migrations
USER 10001
EXPOSE 8000
CMD ["uvicorn", "iv_profile.main:app", "--host", "0.0.0.0", "--port", "8000"]
