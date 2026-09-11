"""The database circuit breaker: a dead cache must be cheap, not just survivable.

``guarded`` already turns a database outage into a cache miss, but on its own it
pays the full connect cost on *every* request to rediscover an outage the
previous request already found — measured at 8s per request against a refused
Postgres (16s where a route touches it twice). These tests pin the breaker that
makes the second and subsequent failures free.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import DatabaseState, describe_exception, guarded

NOW = datetime(2026, 7, 15, 12, 0, 0, tzinfo=UTC)
COOLDOWN = 30.0


def _failed_state(*, cooldown: float = COOLDOWN) -> DatabaseState:
    state = DatabaseState()
    state.record_failure("ConnectionRefusedError: refused", cooldown_seconds=cooldown)
    return state


# ── should_skip ─────────────────────────────────────────────────────────────
def test_healthy_state_never_skips() -> None:
    assert DatabaseState().should_skip(now=NOW) is False


def test_skips_while_the_cooldown_is_running() -> None:
    state = _failed_state()
    assert state.retry_at is not None
    assert state.should_skip(now=state.retry_at - timedelta(seconds=1)) is True


def test_probes_once_the_cooldown_elapses() -> None:
    """Half-open: the breaker must let a caller through so recovery is possible.

    A breaker that never re-probes is just an outage that became permanent.
    """
    state = _failed_state()
    assert state.retry_at is not None
    assert state.should_skip(now=state.retry_at + timedelta(seconds=1)) is False


def test_success_closes_the_circuit() -> None:
    state = _failed_state()
    state.record_success()
    assert state.available is True
    assert state.retry_at is None
    assert state.should_skip(now=NOW) is False


# ── guarded ─────────────────────────────────────────────────────────────────
class _FakeSession:
    """Stands in for AsyncSession; guarded only needs `rollback`."""

    def __init__(self) -> None:
        self.rollbacks = 0

    async def rollback(self) -> None:
        self.rollbacks += 1


def _as_session(fake: _FakeSession) -> AsyncSession:
    """Type the structural double as the nominal one `guarded` declares.

    `guarded` only ever calls `.rollback()`, so the fake is a complete stand-in
    in every way that matters — but its signature asks for an `AsyncSession`.
    Narrowing here keeps the lie in one documented place, and keeps the concrete
    fake in hand so tests can still assert on `.rollbacks`.
    """
    return cast(AsyncSession, fake)


@pytest.mark.asyncio
async def test_guarded_skips_the_work_while_the_circuit_is_open(monkeypatch) -> None:
    """The whole point: with the circuit open the DB is never touched."""
    from app.db import session as session_module

    state = _failed_state()
    monkeypatch.setattr(session_module, "db_state", state)

    called = False

    async def work() -> str:
        nonlocal called
        called = True
        return "from-db"

    result = await guarded(_as_session(_FakeSession()), "test.read", work, default="fallback")

    assert called is False, "work() ran despite the circuit being open"
    assert result == "fallback"


@pytest.mark.asyncio
async def test_guarded_runs_the_work_when_healthy(monkeypatch) -> None:
    from app.db import session as session_module

    monkeypatch.setattr(session_module, "db_state", DatabaseState())

    async def work() -> str:
        return "from-db"

    assert (
        await guarded(_as_session(_FakeSession()), "test.read", work, default="fallback")
        == "from-db"
    )


@pytest.mark.asyncio
async def test_a_failure_opens_the_circuit_and_rolls_back(monkeypatch) -> None:
    from app.db import session as session_module

    state = DatabaseState()
    monkeypatch.setattr(session_module, "db_state", state)
    fake_session = _FakeSession()

    async def work() -> str:
        raise ConnectionRefusedError("refused")

    result = await guarded(_as_session(fake_session), "test.read", work, default="fallback")

    assert result == "fallback"
    assert state.available is False
    assert state.should_skip() is True, "the first failure must open the circuit"
    assert fake_session.rollbacks == 1, "a poisoned transaction must be rolled back"


@pytest.mark.asyncio
async def test_a_null_session_short_circuits() -> None:
    async def work() -> str:  # pragma: no cover - must never run
        raise AssertionError("work() ran with no session")

    assert await guarded(None, "test.read", work, default="fallback") == "fallback"


# ── describe_exception ──────────────────────────────────────────────────────
def test_describe_keeps_a_real_driver_message() -> None:
    assert describe_exception(ConnectionRefusedError("refused")) == (
        "ConnectionRefusedError: refused"
    )


def test_describe_explains_a_bare_timeout() -> None:
    """asyncpg raises TimeoutError('') on connect timeout; 'TimeoutError: ' in
    /readyz tells an operator nothing, so the fallback names the knob."""
    described = describe_exception(TimeoutError())
    assert described.startswith("TimeoutError: ")
    assert "DB_CONNECT_TIMEOUT_SECONDS" in described
