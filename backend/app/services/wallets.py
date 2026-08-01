"""Wallet read paths: summary, holdings, trades, and derived stats."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.session import guarded
from app.domain.amounts import (
    WRAPPED_SOL_MINT,
    lamports_to_sol,
    quantize_usd,
    raw_to_ui,
)
from app.domain.cursor import decode_cursor
from app.domain.freshness import is_fresh
from app.domain.stats import DEFAULT_ACTIVITY_DAYS, TradeFact, derive_wallet_stats
from app.logging import get_logger
from app.providers.base import CAP_WALLET_HOLDINGS, CAP_WALLET_TRADES
from app.providers.registry import ProviderRegistry
from app.repositories.tokens import TokenRepository
from app.repositories.trades import TradeRepository
from app.repositories.wallets import WalletRepository
from app.schemas.common import Meta
from app.schemas.wallets import (
    DailyActivityBucket,
    Holding,
    MostTradedToken,
    TradePage,
    WalletStats,
    WalletSummary,
)
from app.services.base import ServiceResult, utcnow

logger = get_logger(__name__)

SOL_DECIMALS = 9


class WalletService:
    def __init__(
        self,
        session: AsyncSession | None,
        registry: ProviderRegistry,
        settings: Settings,
    ) -> None:
        self._session = session
        self._registry = registry
        self._settings = settings
        self._wallets = WalletRepository(session)
        self._tokens = TokenRepository(session)
        self._trades = TradeRepository(session)

    # ── Holdings ────────────────────────────────────────────────────────────
    async def get_holdings(self, address: str) -> ServiceResult[list[Holding]]:
        now = utcnow()

        wallet = await guarded(
            self._session,
            "wallet.read",
            lambda: self._wallets.get_by_address(address),
            default=None,
        )
        if wallet is not None and is_fresh(
            wallet.holdings_fetched_at, self._settings.holdings_ttl_seconds, now=now
        ):
            stored = await guarded(
                self._session,
                "holdings.read",
                lambda: self._wallets.list_holdings(wallet.id),
                default=None,
            )
            if stored:
                return ServiceResult(
                    data=stored,
                    meta=self._registry.cached_meta(
                        CAP_WALLET_HOLDINGS, address, wallet.holdings_fetched_at or now
                    ),
                )

        resolution = await self._registry.resolve(
            CAP_WALLET_HOLDINGS, address, cache_key=address
        )
        holdings: list[Holding] = resolution.value or []

        await guarded(
            self._session,
            "holdings.persist",
            lambda: self._persist_holdings(address, holdings, resolution.fetched_at),
        )
        return ServiceResult(data=holdings, meta=resolution.to_meta())

    async def _persist_holdings(
        self, address: str, holdings: list[Holding], fetched_at: datetime
    ) -> None:
        sol_balance_raw, total_value = _portfolio_totals(holdings)

        wallet_id = await self._wallets.upsert(
            address,
            sol_balance_raw=sol_balance_raw,
            total_value_usd=total_value,
            holdings_fetched_at=fetched_at,
        )

        # Holdings carry authoritative on-chain decimals — often the only place we
        # can learn them, since DexScreener never reports decimals.
        ids = await self._tokens.ensure_from_holdings(
            [
                (h.mint, h.decimals, h.symbol, h.name, h.logo_uri)
                for h in holdings
            ]
        )
        rows = [
            (ids[h.mint], h.amount_raw, h.value_usd)
            for h in holdings
            if h.mint in ids
        ]
        await self._wallets.replace_holdings(wallet_id, rows)
        await self._wallets.commit()

    # ── Summary ─────────────────────────────────────────────────────────────
    async def get_summary(self, address: str) -> ServiceResult[WalletSummary]:
        """Derived from holdings, so the two endpoints can never disagree."""
        result = await self.get_holdings(address)
        holdings = result.data
        sol_balance_raw, total_value = _portfolio_totals(holdings)

        wallet = await guarded(
            self._session,
            "wallet.read_summary",
            lambda: self._wallets.get_by_address(address),
            default=None,
        )
        top = next((h for h in holdings if h.value_usd), None)

        return ServiceResult(
            data=WalletSummary(
                address=address,
                sol_balance_raw=sol_balance_raw,
                sol_balance=lamports_to_sol(sol_balance_raw),
                total_value_usd=total_value,
                holdings_count=len(holdings),
                top_holding_symbol=top.symbol if top else None,
                holdings_fetched_at=(
                    wallet.holdings_fetched_at if wallet else result.meta.fetched_at
                ),
                trades_fetched_at=wallet.trades_fetched_at if wallet else None,
            ),
            meta=result.meta,
        )

    # ── Trades ──────────────────────────────────────────────────────────────
    async def get_trades(
        self, address: str, limit: int, cursor: str | None
    ) -> ServiceResult[TradePage]:
        now = utcnow()
        # Validate the cursor before any I/O so a malformed one is a fast 422.
        after = decode_cursor(cursor) if cursor else None

        wallet = await guarded(
            self._session,
            "wallet.read_trades",
            lambda: self._wallets.get_by_address(address),
            default=None,
        )
        if wallet is not None and is_fresh(
            wallet.trades_fetched_at, self._settings.trades_ttl_seconds, now=now
        ):
            cached_page = await self._page_from_db(wallet.id, limit, after)
            if cached_page is not None and (cached_page.items or after is not None):
                return ServiceResult(
                    data=cached_page,
                    meta=self._registry.cached_meta(
                        CAP_WALLET_TRADES, address, wallet.trades_fetched_at or now
                    ),
                )

        resolution = await self._registry.resolve(
            CAP_WALLET_TRADES,
            address,
            limit,
            cursor,
            cache_key=f"{address}:{limit}:{cursor or ''}",
        )
        page: TradePage = resolution.value

        await guarded(
            self._session,
            "trades.persist",
            lambda: self._persist_trades(address, page, resolution.fetched_at),
        )
        return ServiceResult(data=page, meta=resolution.to_meta())

    async def _page_from_db(
        self, wallet_id: int, limit: int, after: tuple[datetime, str] | None
    ) -> TradePage | None:
        from app.domain.cursor import encode_cursor
        from app.schemas.common import PageInfo

        result = await guarded(
            self._session,
            "trades.page",
            lambda: self._trades.page_for_wallet(wallet_id, limit=limit, after=after),
            default=None,
        )
        if result is None:
            return None

        items, has_more = result
        next_cursor = (
            encode_cursor(items[-1].block_time, items[-1].signature)
            if has_more and items
            else None
        )
        return TradePage(
            items=items,
            page_info=PageInfo(next_cursor=next_cursor, has_more=has_more, limit=limit),
        )

    async def _persist_trades(
        self, address: str, page: TradePage, fetched_at: datetime
    ) -> None:
        if not page.items:
            return

        wallet_id = await self._wallets.upsert(address, trades_fetched_at=fetched_at)
        ids = await self._tokens.ensure_from_holdings(
            [(t.mint, t.decimals, t.symbol, None, None) for t in page.items]
        )

        rows = [
            {
                "signature": trade.signature,
                "token_id": ids[trade.mint],
                "side": trade.side,
                "amount_raw": trade.amount_raw,
                "sol_amount_raw": trade.sol_amount_raw,
                "usd_value": trade.usd_value,
                "block_time": trade.block_time,
            }
            for trade in page.items
            if trade.mint in ids
        ]
        await self._trades.upsert_many(wallet_id, rows)
        await self._trades.commit()

    # ── Stats ───────────────────────────────────────────────────────────────
    async def get_stats(
        self, address: str, days: int = DEFAULT_ACTIVITY_DAYS
    ) -> ServiceResult[WalletStats]:
        """Derived metrics over the wallet's trade history.

        Reads from Postgres when it can, because stats need the *whole* window
        rather than one page. With the database unavailable it falls back to
        computing over a single provider page — a smaller sample, but the endpoint
        still answers instead of failing.
        """
        now = utcnow()
        since = now - timedelta(days=days)

        wallet = await guarded(
            self._session,
            "wallet.read_stats",
            lambda: self._wallets.get_by_address(address),
            default=None,
        )
        meta: Meta
        # Written as one condition rather than via a `needs_refresh` flag so the
        # `else` branch below genuinely knows `wallet` is not None, instead of
        # that only being true by inspection.
        if wallet is None or not is_fresh(
            wallet.trades_fetched_at, self._settings.trades_ttl_seconds, now=now
        ):
            # Pull one generous page so a cold wallet still produces real stats.
            trades_result = await self.get_trades(address, limit=100, cursor=None)
            meta = trades_result.meta
            facts = [
                TradeFact(
                    mint=trade.mint,
                    side=trade.side,
                    block_time=trade.block_time,
                    usd_value=trade.usd_value,
                    symbol=trade.symbol,
                )
                for trade in trades_result.data.items
            ]
            wallet = await guarded(
                self._session,
                "wallet.reread_stats",
                lambda: self._wallets.get_by_address(address),
                default=None,
            )
        else:
            meta = self._registry.cached_meta(
                CAP_WALLET_TRADES, address, wallet.trades_fetched_at or now
            )
            facts = []

        if wallet is not None:
            stored = await guarded(
                self._session,
                "stats.facts",
                lambda: self._trades.facts_for_wallet(wallet.id, since=since),
                default=None,
            )
            if stored:
                facts = stored

        derived = derive_wallet_stats(facts, now=now, days=days)

        return ServiceResult(
            data=WalletStats(
                address=address,
                trade_count=derived.trade_count,
                buy_count=derived.buy_count,
                sell_count=derived.sell_count,
                buy_sell_ratio=derived.buy_sell_ratio,
                unique_tokens=derived.unique_tokens,
                total_volume_usd=derived.total_volume_usd,
                most_traded_token=(
                    MostTradedToken(
                        mint=derived.most_traded_token.mint,
                        symbol=derived.most_traded_token.symbol,
                        trade_count=derived.most_traded_token.trade_count,
                    )
                    if derived.most_traded_token
                    else None
                ),
                window_days=derived.window_days,
                daily_activity=[
                    DailyActivityBucket(
                        day=bucket.day,
                        trades=bucket.trades,
                        buys=bucket.buys,
                        sells=bucket.sells,
                        volume_usd=bucket.volume_usd,
                    )
                    for bucket in derived.daily_activity
                ],
                first_trade_at=derived.first_trade_at,
                last_trade_at=derived.last_trade_at,
            ),
            meta=meta,
        )

    async def count(self) -> int:
        result = await guarded(
            self._session, "wallets.count", self._wallets.count, default=0
        )
        return result or 0


def _portfolio_totals(holdings: list[Holding]) -> tuple[Decimal, Decimal | None]:
    """Extract the native SOL balance and total USD value from a holdings list.

    Native SOL arrives as a synthetic holding keyed by the wrapped-SOL mint (the
    provider Protocol returns only ``list[Holding]``, with nowhere else to put it),
    so it is pulled back out here to populate ``wallets.sol_balance_raw``.
    """
    sol_balance_raw = Decimal(0)
    total = Decimal(0)
    priced = False

    for holding in holdings:
        if holding.mint == WRAPPED_SOL_MINT:
            sol_balance_raw = holding.amount_raw
        if holding.value_usd is not None:
            total += holding.value_usd
            priced = True
        elif holding.price_usd is not None:
            computed = quantize_usd(
                raw_to_ui(holding.amount_raw, holding.decimals) * holding.price_usd
            )
            if computed is not None:
                total += computed
                priced = True

    return sol_balance_raw, quantize_usd(total) if priced else None
