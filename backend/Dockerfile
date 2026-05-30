# ConstraintAlpha backend — production Dockerfile
# Built via `az acr build` (see spec/SPEC_DEPLOYMENT.yaml build_strategy).
# Two-stage: builder installs deps into a virtualenv, runtime image
# carries only Python + the venv + our source.

# ----- Stage 1: builder ----------------------------------------------------
# Build the venv at the SAME absolute path the runtime stage will use, so
# venv shebangs (which embed an absolute python path) stay valid after the
# COPY --from=builder. Building under /build and copying to /app breaks
# bin scripts like `uvicorn` because their shebang stays pointing at
# /build/.venv/bin/python, which doesn't exist in the runtime image.
FROM python:3.12-slim AS builder

RUN pip install --no-cache-dir uv==0.5.11

WORKDIR /app

COPY pyproject.toml uv.lock ./

# --frozen ensures the lockfile is authoritative.
# --no-dev drops dev-only deps (pyproject.toml today has none).
RUN uv sync --frozen --no-dev

# ----- Stage 2: runtime ----------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Pull in the resolved virtualenv from the builder stage. Paths match
# because both stages used /app as the WORKDIR (see comment above).
COPY --from=builder /app/.venv /app/.venv

COPY . /app

ENV PORT=8000
EXPOSE 8000

# Use `python -m uvicorn` instead of bare `uvicorn` so we don't rely on
# the venv's bin/uvicorn shebang resolving. The venv's python on PATH is
# enough to launch the ASGI app — lifespan still starts cron_worker.
CMD ["sh", "-c", "python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
