# Build context is the repository root: docker build -f jobs/evaluation/Dockerfile .
# The evaluation harness. It drives the system through the gateway, like a user, so the image
# holds no secret and needs no internet. The Verdict Engine is copied in for `iv_evaluation.tune`.
FROM python:3.12.10-slim-bookworm AS build
WORKDIR /app
COPY jobs/evaluation/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.10-slim-bookworm
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=build /install /usr/local
COPY libs/common/ivcommon ./ivcommon
COPY services/verdict/src/ ./
COPY jobs/evaluation/src/ ./
# Settings, the labelled set and the stored baseline, at the paths iv_evaluation.config looks for.
COPY jobs/evaluation/config.yaml ./evaluation.yaml
COPY eval/labelled ./eval/labelled
COPY eval/results ./eval/results
USER 10001
# Same command as k8s/jobs/evaluation/job.yaml: exit 0 when the run finished, the numbers are on
# the last stdout line (`EVAL_RESULT {...}`), the result file goes to /tmp (writable by any user).
CMD ["python", "-m", "iv_evaluation.run", "--exit-zero", "--out", "/tmp/eval-results"]
