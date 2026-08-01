"""FastAPI dependency wiring.

Keeps the layering explicit: routers depend on services, services are constructed
here with a session and the shared registry. The registry lives on ``app.state``
because its providers own HTTP connection pools and circuit-breaker state that
must be shared across requests, not rebuilt per request.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.session import session_dependency
from app.providers.registry import ProviderRegistry
from app.services.stats import StatsService
from app.services.tokens import TokenService
from app.services.wallets import WalletService


def get_registry(request: Request) -> ProviderRegistry:
    # `app.state` is untyped by construction, so this is where the registry
    # re-enters the typed world. The check is not ceremony: reaching a route
    # without it means the lifespan never ran, and saying so beats an
    # AttributeError raised somewhere deeper in a service.
    registry = request.app.state.registry
    if not isinstance(registry, ProviderRegistry):
        raise RuntimeError(
            "provider registry missing from application state; "
            "the application lifespan did not run"
        )
    return registry


SettingsDep = Annotated[Settings, Depends(get_settings)]
# `None` when no engine could be built (missing driver, malformed DATABASE_URL).
# Services treat that as a permanent cache miss and serve from providers.
SessionDep = Annotated[AsyncSession | None, Depends(session_dependency)]
RegistryDep = Annotated[ProviderRegistry, Depends(get_registry)]


def get_token_service(
    session: SessionDep, registry: RegistryDep, settings: SettingsDep
) -> TokenService:
    return TokenService(session, registry, settings)


def get_wallet_service(
    session: SessionDep, registry: RegistryDep, settings: SettingsDep
) -> WalletService:
    return WalletService(session, registry, settings)


def get_stats_service(
    session: SessionDep, registry: RegistryDep, settings: SettingsDep
) -> StatsService:
    return StatsService(session, registry, settings)


TokenServiceDep = Annotated[TokenService, Depends(get_token_service)]
WalletServiceDep = Annotated[WalletService, Depends(get_wallet_service)]
StatsServiceDep = Annotated[StatsService, Depends(get_stats_service)]

# ── Shared query parameters ─────────────────────────────────────────────────
# Upper bounds exist so one request cannot ask for an unbounded result set.
LimitQuery = Annotated[
    int,
    Query(
        ge=1,
        le=100,
        description="Maximum number of items to return.",
        examples=[20],
    ),
]

CandleLimitQuery = Annotated[
    int,
    Query(
        ge=1,
        le=1000,
        description="Number of candles to return, most recent last.",
        examples=[100],
    ),
]

CursorQuery = Annotated[
    str | None,
    Query(
        description=(
            "Opaque keyset cursor from a previous response's `page_info.next_cursor`. "
            "Omit for the first page. Treat it as opaque — it encodes "
            "`(block_time, signature)` and is validated on the server."
        ),
        examples=[None],
    ),
]
