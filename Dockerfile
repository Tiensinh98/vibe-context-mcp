# syntax=docker/dockerfile:1
#
# Server image for Azure Container Apps, which runs linux/amd64 only:
#   docker build --platform linux/amd64 -t vibe-context .
# The same image runs migrations and the admin CLI, see docs/deployment.md.

# Both stages need the same Python, because the virtual environment is copied between them.
ARG PYTHON_IMAGE=python:3.12-slim-trixie

FROM ghcr.io/astral-sh/uv:0.11.7 AS uv

FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

# The model is part of the image: starting needs no download and no internet access.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN .venv/bin/python -c "import sys; from fastembed import TextEmbedding; \
TextEmbedding(sys.argv[1], cache_dir='/models')" "$EMBEDDING_MODEL" \
    && chmod -R a+rX /models

FROM ${PYTHON_IMAGE}
# Security fixes of the distribution. pip is not needed at runtime.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y --root-user-action=ignore pip \
    && useradd --uid 1001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /srv
COPY --from=builder /models /models
COPY --from=builder /srv/.venv .venv
COPY alembic.ini ./
COPY migrations migrations
COPY app app

ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV PATH="/srv/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    EMBEDDING_MODEL=$EMBEDDING_MODEL \
    EMBEDDING_CACHE_DIR=/models \
    HF_HUB_OFFLINE=1

# The files belong to root, so the server cannot change its own code.
USER 1001
EXPOSE 8000

# For local use; Azure Container Apps has its own probes.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4)"]

CMD ["uvicorn", "--factory", "app.api.main:create_app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-server-header", "--timeout-graceful-shutdown", "5"]
