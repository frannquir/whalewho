"""Shared fixtures.

Two rules the whole suite depends on:

* **No test sleeps and no test reaches the network.** Anything time-dependent
  takes an injected clock (:class:`FakeClock`); anything HTTP goes through respx.
  A suite that waits on wall-clock time is a suite people stop running.
* **No test needs Postgres.** The database is a cache, so every read path already
  works without it. The handful of tests that do want real SQL opt in via the
  ``db_session`` fixture and skip cleanly when ``TEST_DATABASE_URL`` is unset.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base
from app.main import create_app
from app.providers.registry import ProviderRegistry

# Set on the environment rather than defaulted in code: a suite that silently
# points at a developer's real database is a bad surprise exactly once.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


class FakeClock:
    """A monotonic clock that only moves when a test moves it.

    Every deadline in ``app/providers/budget.py`` — bucket refill, breaker
    cooldown — is expressed against an injectable ``Clock``, so tests assert the
    real boundary conditions instantly instead of sleeping past them and hoping.
    """

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    async def sleep(self, seconds: float) -> None:
        """Drop-in for ``asyncio.sleep`` that advances time instead of waiting.

        Recording each duration lets a test assert *how long* the code wanted to
        wait, which is the interesting part; actually waiting is not.
        """
        self.slept.append(seconds)
        self.now += seconds

    @property
    def total_slept(self) -> float:
        return sum(self.slept)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def fixed_now() -> datetime:
    """A stable UTC instant, so date-bucketing assertions are reproducible.

    Deliberately mid-month and mid-day: a boundary-adjacent value would let a
    bug that is off by one day or one timezone pass by luck.
    """
    return datetime(2026, 7, 15, 12, 30, 45, tzinfo=UTC)


@pytest.fixture
def settings() -> Settings:
    """Demo-mode settings: no credentials, no scheduler, no live providers."""
    return Settings(
        demo_mode=True,
        scheduler_enabled=False,
        log_level="WARNING",
        helius_api_key=None,
        birdeye_api_key=None,
    )


@pytest.fixture
def live_settings() -> Settings:
    """Settings with demo mode off and keys present, so adapters are exercised.

    Provider tests need the registry to actually *call* HeliusProvider and
    friends; demo mode short-circuits straight to the fixtures, which is the
    opposite of what those tests are checking.
    """
    return Settings(
        demo_mode=False,
        scheduler_enabled=False,
        log_level="WARNING",
        helius_api_key="test-helius-key",
        birdeye_api_key="test-birdeye-key",
    )


@pytest.fixture
def registry(settings: Settings) -> ProviderRegistry:
    return ProviderRegistry(settings)


@pytest.fixture
def app(settings: Settings):
    """The real application, wired exactly as ``uvicorn`` would wire it."""
    return create_app(settings)


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    """An ASGI-transport client with the lifespan actually running.

    Entering the lifespan matters: it is what populates ``app.state.registry``,
    and every endpoint depends on it. A client without it tests a different
    application than the one that ships.
    """
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        async with app.router.lifespan_context(app):
            yield http


# ── Optional real-database fixtures ─────────────────────────────────────────
requires_db = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="set TEST_DATABASE_URL to run tests that need a real Postgres",
)


@pytest_asyncio.fixture
async def db_engine():
    """A scratch engine with the schema created from the models.

    ``Base.metadata.create_all`` rather than ``alembic upgrade head``: this
    fixture is for exercising repository SQL, and the migration's agreement with
    the models is verified separately by ``alembic check``. Using the models here
    keeps a schema-drift failure from showing up as unrelated repository errors.
    """
    if TEST_DATABASE_URL is None:
        pytest.skip("TEST_DATABASE_URL is not set")

    engine = create_async_engine(TEST_DATABASE_URL, poolclass=None)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncIterator[AsyncSession]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False, autoflush=False)
    async with factory() as session:
        yield session
        await session.close()


# ── Helpers ─────────────────────────────────────────────────────────────────
@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def envelope_of() -> Callable[[httpx.Response], dict]:
    """Assert the uniform envelope and hand back the parsed body."""

    def _extract(response: httpx.Response) -> dict:
        body = response.json()
        assert isinstance(body, dict), f"expected an object, got {type(body).__name__}"
        assert "data" in body, f"response has no data key: {sorted(body)}"
        assert "meta" in body, f"response has no meta key: {sorted(body)}"
        return body

    return _extract


__all__ = ["FakeClock", "requires_db"]
