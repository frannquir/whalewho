"""Migration-state introspection for ``/readyz``.

A database that is *reachable* is not the same as a database that is *usable*: a
schema one revision behind head will accept a connection and then fail the first
query that touches a new column. ``/readyz`` reporting only connectivity would
call that healthy, so this module answers the sharper question — is the schema at
head?

The verdict is diagnostic, never fatal. Postgres is a cache here (see
``app/db/session.py``), so "behind head" and "unreachable" both degrade the
service rather than taking it out of rotation; the read paths already fall
through to providers and fixtures either way. What this buys is that the degraded
state names its own cause instead of surfacing as mystery query failures.

Nothing here raises: every failure mode is folded into :class:`MigrationState`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection

from app.config import Settings
from app.db.session import get_engine
from app.logging import get_logger

logger = get_logger(__name__)

# app/db/migrations.py -> app/db -> app -> repository root
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
ALEMBIC_DIR = PROJECT_ROOT / "alembic"


@dataclass(frozen=True, slots=True)
class MigrationState:
    """What the database says about its own schema version.

    ``at_head`` is deliberately three-valued via ``known``: "behind head" and "we
    could not ask" are different facts, and collapsing them would report a down
    database as a migration problem.
    """

    at_head: bool
    known: bool
    current: str | None
    head: str | None
    detail: str

    @property
    def ready(self) -> bool:
        return self.known and self.at_head


def _unknown(detail: str, *, head: str | None = None) -> MigrationState:
    return MigrationState(
        at_head=False, known=False, current=None, head=head, detail=detail
    )


def _join(revisions: tuple[str, ...]) -> str | None:
    """Render a revision tuple. Multiple heads means unmerged branches."""
    if not revisions:
        return None
    return ", ".join(sorted(revisions))


def script_directory() -> ScriptDirectory:
    """Load the migration scripts, preferring ``alembic.ini`` when it is present.

    The fallback matters for a container that ships ``alembic/`` without the ini:
    the only setting this needs from it is ``script_location``, so a missing ini
    is recoverable rather than an error.
    """
    if ALEMBIC_INI.is_file():
        config = Config(str(ALEMBIC_INI))
        config.set_main_option("script_location", str(ALEMBIC_DIR))
        return ScriptDirectory.from_config(config)

    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    return ScriptDirectory.from_config(config)


def expected_heads() -> tuple[str, ...]:
    """Head revision(s) defined by the migration scripts on disk."""
    return tuple(script_directory().get_heads())


def _current_heads(connection: Connection) -> tuple[str, ...]:
    """Revision(s) stamped in ``alembic_version``.

    Returns ``()`` when the table does not exist, which is what an
    never-migrated database looks like — not an error.
    """
    return tuple(MigrationContext.configure(connection).get_current_heads())


async def check_migrations(settings: Settings | None = None) -> MigrationState:
    """Compare the database's stamped revision against the scripts on disk."""
    try:
        head_revisions = expected_heads()
    except Exception as exc:  # noqa: BLE001 - a broken script dir is arbitrary
        message = f"{type(exc).__name__}: {exc}"
        logger.error("migrations.scripts_unreadable", error=message[:300])
        return _unknown(f"migration scripts unreadable: {message[:200]}")

    head = _join(head_revisions)

    engine = get_engine(settings)
    if engine is None:
        return _unknown("database unavailable; migration state unknown", head=head)

    try:
        async with engine.connect() as connection:
            current_revisions = await connection.run_sync(_current_heads)
    except Exception as exc:  # noqa: BLE001 - driver errors are not all SQLAlchemyError
        message = f"{type(exc).__name__}: {exc}"
        return _unknown(
            f"database unavailable; migration state unknown: {message[:200]}", head=head
        )

    current = _join(current_revisions)

    if not head_revisions:
        return MigrationState(
            at_head=True,
            known=True,
            current=current,
            head=None,
            detail="no migrations defined",
        )

    if not current_revisions:
        return MigrationState(
            at_head=False,
            known=True,
            current=None,
            head=head,
            detail=(
                f"schema has never been migrated; head is {head}. "
                "Run `alembic upgrade head`."
            ),
        )

    if set(current_revisions) == set(head_revisions):
        return MigrationState(
            at_head=True,
            known=True,
            current=current,
            head=head,
            detail=f"at head ({head})",
        )

    return MigrationState(
        at_head=False,
        known=True,
        current=current,
        head=head,
        detail=(
            f"schema is at {current} but head is {head}. Run `alembic upgrade head`."
        ),
    )
