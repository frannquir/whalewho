"""Alembic environment.

Two rules this file exists to enforce:

* **The URL comes from :class:`app.config.Settings`, never from the ini.** One
  source of truth means ``alembic upgrade head`` and the running app cannot
  disagree about which database they mean, and ``DATABASE_URL`` in the
  environment works the same for both.
* **Online mode drives the same async engine the app uses.** Migrating through
  asyncpg rather than a second sync driver keeps ``psycopg`` out of the
  dependency list and proves the configured URL is one the app can actually
  connect with.

Offline mode (``--sql``) emits DDL without a connection, for the case where a
DBA applies the change by hand.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.config import get_settings

# Importing the models package is what populates ``Base.metadata``; without it
# autogenerate compares against an empty schema and helpfully drops every table.
from app.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def database_url() -> str:
    """The URL to migrate, resolved the same way the application resolves it.

    ``-x url=...`` wins so a one-off migration against a scratch or restored
    database does not require editing the environment.
    """
    override = context.get_x_argument(as_dictionary=True).get("url")
    return override or get_settings().database_url


def _configure(**kwargs: object) -> None:
    """Shared comparison options for both modes.

    ``compare_type`` and ``compare_server_default`` are on because the whole
    point of this schema is that ``NUMERIC(38, 0)`` stays ``NUMERIC(38, 0)`` and
    a ``TIMESTAMPTZ`` never silently becomes a naive ``TIMESTAMP``. Without them
    autogenerate reports an empty diff for exactly the drift that matters here.
    """
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        # Keeps a batch of ALTERs in one transaction on Postgres.
        transaction_per_migration=True,
        **kwargs,  # type: ignore[arg-type]
    )


def run_migrations_offline() -> None:
    """Emit DDL to stdout without connecting."""
    _configure(
        url=database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def _run_migrations(connection: Connection) -> None:
    _configure(connection=connection)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Connect with the app's async driver and run the migrations."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = database_url()

    engine = async_engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)

    async with engine.connect() as connection:
        await connection.run_sync(_run_migrations)

    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
