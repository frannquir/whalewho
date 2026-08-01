"""Landing-page aggregates and readiness reporting."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.migrations import check_migrations
from app.db.session import db_state, guarded
from app.domain.amounts import quantize_usd, to_decimal
from app.providers.registry import ProviderRegistry
from app.repositories.candles import CandleRepository
from app.repositories.tokens import TokenRepository
from app.repositories.trades import TradeRepository
from app.repositories.wallets import WalletRepository
from app.schemas.meta import ReadinessComponent, ReadinessStatus, StatsOverview
from app.services.base import ServiceResult, utcnow
from app.services.tokens import TokenService


class StatsService:
    def __init__(
        self,
        session: AsyncSession | None,
        registry: ProviderRegistry,
        settings: Settings,
    ) -> None:
        self._session = session
        self._registry = registry
        self._settings = settings
        self._tokens = TokenRepository(session)
        self._wallets = WalletRepository(session)
        self._trades = TradeRepository(session)
        self._candles = CandleRepository(session)

    async def get_overview(self) -> ServiceResult[StatsOverview]:
        """Headline numbers for the landing page.

        Counts come from Postgres (what we have cached), while the market
        aggregates come from the live trending list — so the page has real numbers
        on a completely cold database.
        """
        token_service = TokenService(self._session, self._registry, self._settings)
        trending = await token_service.get_trending(self._settings.trending_refresh_limit)
        sample = trending.data

        tracked_tokens = await guarded(
            self._session, "stats.token_count", self._tokens.count, default=0
        )
        tracked_wallets = await guarded(
            self._session, "stats.wallet_count", self._wallets.count, default=0
        )
        trades_indexed = await guarded(
            self._session, "stats.trade_count", self._trades.count, default=0
        )

        market_cap = Decimal(0)
        volume = Decimal(0)
        changes: list[Decimal] = []
        for token in sample:
            if token.market_cap_usd:
                market_cap += token.market_cap_usd
            if token.volume_24h_usd:
                volume += token.volume_24h_usd
            change = to_decimal(token.price_change_24h)
            if change is not None:
                changes.append(change)

        # Pair each token with its change so the sort key is a plain Decimal.
        # Filtering `price_change_24h is not None` inside the comprehension does
        # not carry that knowledge into the `key=` lambda, and an unpriced token
        # reaching `max()` would be a TypeError at request time.
        priced = [
            (token, change)
            for token in sample
            if (change := token.price_change_24h) is not None
        ]
        top_gainer = max(priced, key=lambda pair: pair[1])[0] if priced else None
        top_loser = min(priced, key=lambda pair: pair[1])[0] if priced else None

        average_change = (
            (sum(changes) / Decimal(len(changes))).quantize(Decimal("0.0001"))
            if changes
            else None
        )

        return ServiceResult(
            data=StatsOverview(
                tracked_tokens=max(tracked_tokens or 0, len(sample)),
                tracked_wallets=tracked_wallets or 0,
                trades_indexed=trades_indexed or 0,
                total_market_cap_usd=quantize_usd(market_cap),
                total_volume_24h_usd=quantize_usd(volume),
                avg_price_change_24h=average_change,
                top_gainer=top_gainer,
                top_loser=top_loser,
                trending_sample_size=len(sample),
                generated_at=utcnow(),
            ),
            meta=trending.meta,
        )

    async def readiness(self) -> ReadinessStatus:
        """Readiness that tolerates a dead cache.

        The service is ready as long as it can answer requests. Postgres being
        down means no persistence and more provider traffic — degraded, not
        unavailable — so it does not flip the pod out of rotation.
        """
        components: list[ReadinessComponent] = []

        db_ok = await guarded(
            self._session, "readyz.db", self._tokens.count, default=None
        )
        components.append(
            ReadinessComponent(
                name="database",
                ready=db_ok is not None,
                detail=(
                    f"{db_ok} tokens cached"
                    if db_ok is not None
                    else f"unavailable: {db_state.last_error}; serving without persistence"
                ),
            )
        )

        # A reachable database is not necessarily a migrated one, and a schema
        # behind head fails on the first query touching a new column. Reported
        # separately so that shows up as its own cause rather than as a generic
        # database failure — and, like the database itself, only degrades.
        migrations = await check_migrations(self._settings)
        components.append(
            ReadinessComponent(
                name="migrations", ready=migrations.ready, detail=migrations.detail
            )
        )

        enabled = [
            provider
            for provider in self._registry.status_panel().providers
            if provider.enabled and provider.name != "snapshot"
        ]
        components.append(
            ReadinessComponent(
                name="providers",
                ready=True,
                detail=(
                    f"{len(enabled)} live provider(s) enabled"
                    if enabled
                    else "no live providers; serving fixtures only"
                ),
            )
        )

        try:
            loaded = self._registry.preload_fixtures()
            fixtures_ready, detail = True, f"{loaded} fixture file(s) loaded"
        except Exception as exc:  # noqa: BLE001
            fixtures_ready, detail = False, str(exc)[:200]
        components.append(
            ReadinessComponent(name="fixtures", ready=fixtures_ready, detail=detail)
        )

        # Fixtures are the one hard requirement: without them a provider outage has
        # nothing to fall back to.
        ready = fixtures_ready
        if ready and all(component.ready for component in components):
            status = "ok"
        elif ready:
            status = "degraded"
        else:
            status = "unavailable"

        return ReadinessStatus(status=status, ready=ready, components=components)
