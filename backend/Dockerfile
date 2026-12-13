# syntax=docker/dockerfile:1
# QuantEdge API — FastAPI + quant/ML stack (CPU-only PyTorch).
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app

# Dependencies first (cached layer); the lockfile pins the CPU-only torch wheel index.
COPY pyproject.toml uv.lock .python-version ./
# The uv download cache lives in a BuildKit cache mount, not in the image layer.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home --uid 10001 quantedge && mkdir -p /data/artifacts && chown -R quantedge /data /app
USER quantedge
ENV PATH="/opt/venv/bin:$PATH" ARTIFACT_DIR=/data/artifacts PORT=8000
EXPOSE 8000

# Apply migrations, then serve. Single worker: the in-process job runner and rate limiter are per-process.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
