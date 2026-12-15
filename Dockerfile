# syntax=docker/dockerfile:1

# ---- Stage 1: build the virtualenv with all dependencies ----
FROM python:3.15-slim AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---- Stage 2: small runtime image, no build tools, non-root ----
FROM python:3.15-slim AS runtime

ARG GIT_SHA=dev
LABEL org.opencontainers.image.title="harbor-lane-inventory-demo" \
      org.opencontainers.image.description="Demo FastAPI service (fictional business) for a Docker and GitHub Actions CI/CD example" \
      org.opencontainers.image.source="https://github.com/seemefaceless/docker-github-actions-cicd-demo" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.revision="${GIT_SHA}"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_VERSION="${GIT_SHA}"

# Fixed numeric UID/GID so volume permissions and Kubernetes runAsUser are predictable.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /srv
COPY --chown=app:app app ./app

USER 10001:10001
EXPOSE 8000

# Uses the standard library, so the image needs no curl or wget.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
