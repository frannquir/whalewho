# syntax=docker/dockerfile:1

# ── Builder ──────────────────────────────────────────────────────────────────
# Only third-party dependencies are installed here, never the local `app`
# package itself. `pip install .` would build a wheel from
# `[tool.setuptools.packages.find] include = ["app*"]`, which collects `.py`
# files only — nothing declares `app/fixtures/*.json` as package data, so those
# five committed fixtures (the whole point of demo mode) would silently vanish
# from the installed copy. The dependency list is extracted straight from
# pyproject.toml instead, and the actual source is added as plain files in the
# runtime stage below, exactly as it already runs in development (never
# pip-installed there either — see `tests/conftest.py`'s rootdir-insertion note).
FROM python:3.12-slim AS builder

WORKDIR /build

COPY pyproject.toml ./

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

RUN python -c "\
import tomllib; \
deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; \
print('\n'.join(deps))" > requirements.txt \
    && pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# ── Runtime ──────────────────────────────────────────────────────────────────
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8000

RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin appuser

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

# Runtime needs only what the process actually touches: the package (with its
# fixtures), the migration scripts, and the alembic config that locates them
# via `%(here)s` — see alembic.ini. No .venv, no tests/, no scripts/, no
# caches; .dockerignore keeps the build context itself from carrying them, and
# this is deliberately selective rather than `COPY . .` on top of that.
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY docker-entrypoint.sh healthcheck.py ./
RUN chmod +x docker-entrypoint.sh

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Liveness only, mirroring /healthz's own contract (see app/routers/meta.py):
# it touches no dependency, so a database blip must not fail the container's
# healthcheck any more than it fails the endpoint itself.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "/app/healthcheck.py"]

ENTRYPOINT ["./docker-entrypoint.sh"]
