#!/bin/sh
# Migrate, then serve. Extra arguments (e.g. `--reload` from compose in
# development) are forwarded to uvicorn via "$@".
set -e

PORT="${PORT:-8000}"

# Postgres is a cache for this app, never a hard dependency (see
# app/db/session.py) — a database that is down or unmigrated must degrade the
# service, not prevent the process from starting, unless an operator has
# explicitly opted into DB_REQUIRED=true.
if alembic upgrade head; then
    echo "docker-entrypoint: schema is at head"
else
    echo "docker-entrypoint: migration failed or database unreachable" >&2
    if [ "${DB_REQUIRED:-false}" = "true" ]; then
        echo "docker-entrypoint: DB_REQUIRED=true; refusing to start without a migrated database" >&2
        exit 1
    fi
    echo "docker-entrypoint: continuing unmigrated; providers and fixtures still serve" >&2
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" "$@"
