"""Engine, session factory, and the "the cache is allowed to be down" policy.

Because Postgres is a cache here, a database outage must degrade the service, not
stop it: with the DB unreachable we still call providers and still fall back to
fixtures. Every database touch therefore goes through :func:`guarded`, which
turns a ``SQLAlchemyError`` into a cache miss and records it for ``/readyz``.

The alternative — letting SQLAlchemy errors bubble into a 500 — would make the
database a hard dependency of a service whose whole point is surviving
dependencies that are down.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, get_settings
from app.logging import get_logger

logger = get_logger(__name__)

# What counts as "the cache is down" rather than "this code is wrong".
#
# ``OSError`` is in here because asyncpg raises bare connection errors —
# ``ConnectionRefusedError``, ``TimeoutError``, DNS failures — from the connect
# path, before SQLAlchemy gets a chance to wrap them in a ``SQLAlchemyError``.
# An unreachable Postgres is the single most likely outage this module exists to
# absorb, so catching only ``SQLAlchemyError`` would let precisely that failure
# escape as a 500 from every endpoint. ``check_database`` below already catches
# broadly for the same reason.
CACHE_FAILURES: tuple[type[Exception], ...] = (SQLAlchemyError, OSError)


class DatabaseState:
    """Tracks whether the cache layer is currently usable, for /readyz."""

    def __init__(self) -> None:
        self.available: bool = True
        self.last_error: str | None = None
        self.last_error_at: datetime | None = None
        self.failure_count: int = 0

    def record_failure(self, error: str) -> None:
        self.available = False
        self.last_error = error[:500]
        self.last_error_at = datetime.now(UTC)
        self.failure_count += 1

    def record_success(self) -> None:
        if not self.available:
            logger.info("db.recovered", failures=self.failure_count)
        self.available = True
        self.last_error = None


db_state = DatabaseState()

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def create_engine(settings: Settings | None = None) -> AsyncEngine:
    settings = settings or get_settings()
    return create_async_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,  # Recycle connections killed by an idle timeout.
        pool_recycle=1800,
    )


def get_engine(settings: Settings | None = None) -> AsyncEngine | None:
    """Build the engine once, returning ``None`` if it cannot be built at all.

    Engine construction — not just connection — can fail: a missing driver or a
    malformed ``DATABASE_URL`` raises here. That must degrade like any other
    database problem, otherwise a config typo turns a service that could still
    serve providers and fixtures into one that 500s on every request.
    """
    global _engine, _sessionmaker
    if _engine is None:
        try:
            _engine = create_engine(settings)
        except Exception as exc:  # noqa: BLE001 - driver import errors are arbitrary
            message = f"{type(exc).__name__}: {exc}"
            db_state.record_failure(message)
            logger.error("db.engine_unavailable", error=message[:300])
            return None
        _sessionmaker = async_sessionmaker(
            _engine, expire_on_commit=False, autoflush=False, class_=AsyncSession
        )
    return _engine


def get_sessionmaker(settings: Settings | None = None) -> async_sessionmaker[AsyncSession] | None:
    if get_engine(settings) is None:
        return None
    return _sessionmaker


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None


async def session_dependency() -> AsyncIterator[AsyncSession | None]:
    """FastAPI dependency yielding a session, or ``None`` if there is no engine.

    No eager connection check: SQLAlchemy connects lazily, so an unreachable
    database surfaces at the first query and is handled by :func:`guarded`.
    """
    factory = get_sessionmaker()
    if factory is None:
        yield None
        return

    async with factory() as session:
        try:
            yield session
        finally:
            await session.close()


async def guarded[T](
    session: AsyncSession | None,
    operation: str,
    work: Callable[[], Awaitable[T]],
    *,
    default: T | None = None,
) -> T | None:
    """Run a database operation, returning ``default`` if the database is down.

    Rolls back so the session is reusable for the rest of the request — without
    that, one failed statement poisons every later statement in the transaction.

    A ``None`` session means there is no usable engine; ``work`` is never called,
    which is what lets services hold repositories they may never be able to use.
    """
    if session is None:
        return default

    try:
        result = await work()
    except CACHE_FAILURES as exc:
        message = f"{type(exc).__name__}: {exc}"
        db_state.record_failure(message)
        logger.warning("db.operation_failed", operation=operation, error=message[:300])
        try:
            await session.rollback()
        except CACHE_FAILURES:
            pass
        return default
    else:
        db_state.record_success()
        return result


async def check_database(settings: Settings | None = None) -> tuple[bool, str | None]:
    """One-shot connectivity probe used by ``/readyz`` and at startup."""
    from sqlalchemy import text

    try:
        engine = get_engine(settings)
        if engine is None:
            return False, db_state.last_error
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - driver errors are not all SQLAlchemyError
        message = f"{type(exc).__name__}: {exc}"
        db_state.record_failure(message)
        return False, message[:300]
    else:
        db_state.record_success()
        return True, None
