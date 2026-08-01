"""Token read paths.

The shape is the same for every endpoint here:

    check what Postgres already has
      -> if it is fresh enough, serve it (cache_hit = true)
      -> otherwise ask the registry, upsert the result, serve that

Postgres failures are absorbed by :func:`app.db.session.guarded`, so a database
outage turns into "always stale", which just means every request goes to a
provider. The endpoint keeps working.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.session import guarded
from app.domain.cursor import decode_cursor, encode_cursor
from app.domain.freshness import is_fresh
from app.logging import get_logger
from app.providers.base import (
    CAP_TOKEN_OHLCV,
    CAP_TOKEN_OVERVIEW,
    CAP_TRENDING,
)
from app.providers.registry import ProviderRegistry
from app.repositories.candles import CandleRepository
from app.repositories.tokens import TokenRepository
from app.repositories.trades import TradeRepository
from app.schemas.common import PageInfo
from app.schemas.tokens import Candle, Interval, TokenOverview, TokenSummary
from app.schemas.wallets import Trade, TradePage
from app.services.base import ServiceResult, utcnow

logger = get_logger(__name__)


@dataclass(slots=True)
class _TrendingEntry:
    """Remembers the *ordering* of a trending list.

    The ``tokens`` table stores each token but not their rank, and rank is the
    whole point of a trending list. Rather than add a column to a schema that is
    meant to stay slim, the ordering is kept in process alongside its fetch time —
    it is derived, cheap to rebuild, and worthless after a restart anyway.
    """

    mints: list[str]
    fetched_at: datetime


class TokenService:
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
        self._candles = CandleRepository(session)
        self._trades = TradeRepository(session)

    # Process-wide so the ordering survives across requests.
    _trending_cache: dict[int, _TrendingEntry] = {}

    # ── Trending ────────────────────────────────────────────────────────────
    async def get_trending(self, limit: int) -> ServiceResult[list[TokenSummary]]:
        now = utcnow()
        cached = self._trending_cache.get(limit)

        if cached is not None and is_fresh(
            cached.fetched_at, self._settings.trending_ttl_seconds, now=now
        ):
            tokens = await guarded(
                self._session,
                "trending.read_cached",
                lambda: self._tokens.list_by_mints_ordered(cached.mints),
                default=None,
            )
            if tokens:
                cached_summaries = [self._tokens.to_summary(token) for token in tokens]
                for rank, summary in enumerate(cached_summaries, start=1):
                    summary.rank = rank
                return ServiceResult(
                    data=cached_summaries,
                    meta=self._registry.cached_meta(
                        CAP_TRENDING, f"limit:{limit}", cached.fetched_at
                    ),
                )

        resolution = await self._registry.resolve(
            CAP_TRENDING, limit, cache_key=f"limit:{limit}"
        )
        summaries: list[TokenSummary] = resolution.value or []

        await guarded(
            self._session,
            "trending.upsert",
            lambda: self._persist_tokens(summaries, resolution.fetched_at),
        )

        self._trending_cache[limit] = _TrendingEntry(
            mints=[summary.mint for summary in summaries], fetched_at=resolution.fetched_at
        )
        return ServiceResult(data=summaries, meta=resolution.to_meta())

    async def _persist_tokens(
        self, summaries: list[TokenSummary], fetched_at: datetime
    ) -> None:
        if not summaries:
            return
        await self._tokens.upsert_many(summaries, fetched_at=fetched_at)
        await self._tokens.commit()

    # ── Overview ────────────────────────────────────────────────────────────
    async def get_overview(self, mint: str) -> ServiceResult[TokenOverview | None]:
        now = utcnow()

        row = await guarded(
            self._session, "token.read", lambda: self._tokens.get_by_mint(mint), default=None
        )
        if row is not None and is_fresh(row.fetched_at, self._settings.token_ttl_seconds, now=now):
            # Served from the cache, so only the columns the slim schema keeps are
            # populated. Provider-only detail (fdv, holders, dex, socials) is null
            # here; the endpoint description documents that.
            return ServiceResult(
                data=self._tokens.to_overview(row),
                meta=self._registry.cached_meta(
                    CAP_TOKEN_OVERVIEW, mint, row.fetched_at or now
                ),
            )

        resolution = await self._registry.resolve(CAP_TOKEN_OVERVIEW, mint, cache_key=mint)
        overview: TokenOverview | None = resolution.value

        if overview is None:
            if row is not None:
                # Upstream has no record but we cached one earlier. A stale answer
                # beats a 404 for a token that demonstrably existed.
                logger.info("token.serving_stale_after_miss", mint=mint)
                meta = self._registry.cached_meta(
                    CAP_TOKEN_OVERVIEW, mint, row.fetched_at or now
                )
                meta.stale = True
                return ServiceResult(data=self._tokens.to_overview(row), meta=meta)
            return ServiceResult(data=None, meta=resolution.to_meta())

        await guarded(
            self._session,
            "token.upsert",
            lambda: self._persist_tokens([overview], resolution.fetched_at),
        )
        return ServiceResult(data=overview, meta=resolution.to_meta())

    # ── Candles ─────────────────────────────────────────────────────────────
    async def get_candles(
        self, mint: str, interval: Interval, limit: int
    ) -> ServiceResult[list[Candle]]:
        now = utcnow()
        cache_key = f"{mint}:{interval.value}:{limit}"

        token_ids: dict[str, int] | None = await guarded(
            self._session,
            "candles.token_lookup",
            lambda: self._tokens.ids_for_mints([mint]),
            default={},
        )
        resolved_id = (token_ids or {}).get(mint)

        if resolved_id is not None:
            latest = await guarded(
                self._session,
                "candles.latest_ts",
                lambda: self._candles.latest_ts(resolved_id, interval),
                default=None,
            )
            # Freshness for a series is the age of its newest bar, not a separate
            # fetched_at column: a series whose last bar is current *is* current.
            if is_fresh(latest, self._settings.candles_ttl_seconds, now=now):
                stored = await guarded(
                    self._session,
                    "candles.read",
                    lambda: self._candles.list_recent(resolved_id, interval, limit),
                    default=None,
                )
                if stored:
                    return ServiceResult(
                        data=stored,
                        meta=self._registry.cached_meta(
                            CAP_TOKEN_OHLCV, cache_key, latest or now
                        ),
                    )

        resolution = await self._registry.resolve(
            CAP_TOKEN_OHLCV, mint, interval.value, limit, cache_key=cache_key
        )
        candles: list[Candle] = resolution.value or []

        if candles:
            await guarded(
                self._session,
                "candles.upsert",
                lambda: self._persist_candles(mint, interval, candles),
            )
        return ServiceResult(data=candles, meta=resolution.to_meta())

    async def _persist_candles(
        self, mint: str, interval: Interval, candles: list[Candle]
    ) -> None:
        ids = await self._tokens.ensure_mints([mint])
        token_id = ids.get(mint)
        if token_id is None:
            return
        await self._candles.upsert_many(token_id, interval, candles)
        await self._candles.commit()

    # ── Recent trades for a token ───────────────────────────────────────────
    async def get_token_trades(
        self, mint: str, limit: int, cursor: str | None
    ) -> ServiceResult[TradePage]:
        """Recent trades touching a mint.

        Served from Postgres only. There is no provider capability for "all trades
        of a token" — Helius indexes by address, not by mint — so this reports what
        we have accumulated from wallet lookups. Empty is a truthful answer for a
        token nobody has queried a wallet for yet, and is documented as such.
        """
        after = decode_cursor(cursor) if cursor else None

        ids: dict[str, int] | None = await guarded(
            self._session,
            "token_trades.lookup",
            lambda: self._tokens.ids_for_mints([mint]),
            default={},
        )
        token_id = (ids or {}).get(mint)

        if token_id is None:
            return ServiceResult(
                data=TradePage(items=[], page_info=PageInfo(has_more=False, limit=limit)),
                meta=self._registry.cached_meta(CAP_TOKEN_OVERVIEW, mint, utcnow()),
            )

        result: tuple[list[Trade], bool] | None = await guarded(
            self._session,
            "token_trades.page",
            lambda: self._trades.page_for_token(token_id, limit=limit, after=after),
            default=([], False),
        )
        items, has_more = result or ([], False)

        next_cursor = (
            encode_cursor(items[-1].block_time, items[-1].signature)
            if has_more and items
            else None
        )
        return ServiceResult(
            data=TradePage(
                items=items,
                page_info=PageInfo(
                    next_cursor=next_cursor, has_more=has_more, limit=limit
                ),
            ),
            meta=self._registry.cached_meta(CAP_TOKEN_OVERVIEW, mint, utcnow()),
        )

    # ── Aggregates ──────────────────────────────────────────────────────────
    async def market_totals(self) -> tuple[Decimal, Decimal, int]:
        result = await guarded(
            self._session,
            "tokens.market_totals",
            self._tokens.market_totals,
            default=(Decimal(0), Decimal(0), 0),
        )
        return result or (Decimal(0), Decimal(0), 0)
