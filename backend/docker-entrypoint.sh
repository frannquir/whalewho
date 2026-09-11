#!/bin/sh
# Migrate, then serve. Extra arguments (e.g. `--reload` from compose in
# development) are forwarded to uvicorn via "$@".
set -e

PORT="${PORT:-8000}"

# Migrating at boot is right where a container starts once and stays up (compose,
# a VM, anything long-lived). It is wrong on a scale-to-zero platform like Cloud
# Run, where every cold start would re-run it: Alembic takes a lock, so
# concurrent starts serialise behind each other, and the cost lands on the first
# visitor after an idle period. Deploy there with RUN_MIGRATIONS=false and run
# `alembic upgrade head` as a separate release step instead — see DEPLOY.md.
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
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
else
    echo "docker-entrypoint: RUN_MIGRATIONS=false; skipping alembic"
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" "$@"
