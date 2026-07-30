"""Fixtures shared by the integration suite.

Everything here exists to make the two rules in ``tests/conftest.py`` hold at the
HTTP level: no test reaches the network, and no test needs Postgres. The
application fixtures in the parent conftest are reused as-is; these only add the
two things an integration test needs that a unit test does not — an app with demo
mode *off*, and a cache layer that is definitively absent rather than slow.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from app.config import ProviderLimits, Settings, get_settings
from app.main import create_app

# A URL whose *driver* does not exist, so `create_async_engine` fails on
# construction instead of on connect.
UNBUILDABLE_DATABASE_URL = "postgresql+nodriver://cache/is/not/here"


@pytest.fixture(autouse=True)
def no_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Guarantee the cache layer is absent, and absent *instantly*.

    Postgres is a cache in this design and none of these tests are about it, so
    the honest way to say so is to make the engine unbuildable: ``get_engine``
    returns ``None``, ``session_dependency`` yields ``None``, and every
    repository call becomes an immediate cache miss down the provider path.

    Leaving the real URL in place would exercise the same code path by a much
    worse route — each database touch would spend two seconds in a TCP timeout
    first, and a developer who happens to have Postgres running on 5432 would
    get different results from the same test.
    """
    monkeypatch.setenv("DATABASE_URL", UNBUILDABLE_DATABASE_URL)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def live_app(live_settings: Settings) -> FastAPI:
    """The real application with demo mode off, so requests reach the adapters.

    Retries are turned down to a single attempt. At the default of three, one
    failing provider costs two real backoff sleeps per call; these tests assert
    *which* provider answered and how the breaker accounted for it, not the retry
    policy, which ``tests/integration/test_registry.py`` covers with an injected
    clock instead.
    """
    single_attempt = ProviderLimits(max_attempts=1)
    return create_app(
        live_settings.model_copy(
            update={
                "dexscreener_limits": single_attempt,
                "birdeye_limits": single_attempt,
                "helius_limits": single_attempt,
            }
        )
    )


@pytest_asyncio.fixture
async def live_client(live_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """``client``, but against ``live_app``. Lifespan runs, as it must."""
    transport = httpx.ASGITransport(app=live_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        async with live_app.router.lifespan_context(live_app):
            yield http
