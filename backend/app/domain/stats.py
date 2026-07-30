"""Derived wallet statistics.

Pure reductions over a list of trades. The repository decides *which* trades to
load; this module decides what they mean. Keeping the arithmetic here means the
30-day bucketing and the buy/sell ratio are unit-testable without a database.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.domain.amounts import quantize_usd, safe_ratio
from app.domain.swaps import BUY, SELL, Side

DEFAULT_ACTIVITY_DAYS = 30


@dataclass(frozen=True, slots=True)
class TradeFact:
    """The minimal projection of a trade that statistics need."""

    mint: str
    side: Side
    block_time: datetime
    usd_value: Decimal | None = None
    symbol: str | None = None


@dataclass(frozen=True, slots=True)
class DailyActivity:
    day: date
    trades: int
    buys: int
    sells: int
    volume_usd: Decimal


@dataclass(frozen=True, slots=True)
class MostTradedToken:
    mint: str
    symbol: str | None
    trade_count: int


@dataclass(frozen=True, slots=True)
class WalletStats:
    trade_count: int
    buy_count: int
    sell_count: int
    buy_sell_ratio: Decimal | None
    unique_tokens: int
    total_volume_usd: Decimal
    most_traded_token: MostTradedToken | None
    daily_activity: tuple[DailyActivity, ...]
    window_days: int
    first_trade_at: datetime | None
    last_trade_at: datetime | None


def _as_utc_date(moment: datetime) -> date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).date()


def build_activity_buckets(
    trades: list[TradeFact],
    *,
    now: datetime,
    days: int = DEFAULT_ACTIVITY_DAYS,
) -> tuple[DailyActivity, ...]:
    """Zero-filled daily buckets, oldest first, always exactly ``days`` long.

    A fixed-length series is what a sparkline needs: the frontend should not
    have to reason about gaps, and "no trades that day" is a real data point.
    """
    if days <= 0:
        return ()

    today = _as_utc_date(now)
    window_start = today - timedelta(days=days - 1)

    grouped: dict[date, list[TradeFact]] = defaultdict(list)
    for trade in trades:
        day = _as_utc_date(trade.block_time)
        if window_start <= day <= today:
            grouped[day].append(trade)

    buckets: list[DailyActivity] = []
    for offset in range(days):
        day = window_start + timedelta(days=offset)
        day_trades = grouped.get(day, [])
        buckets.append(
            DailyActivity(
                day=day,
                trades=len(day_trades),
                buys=sum(1 for trade in day_trades if trade.side == BUY),
                sells=sum(1 for trade in day_trades if trade.side == SELL),
                volume_usd=quantize_usd(
                    sum((trade.usd_value or Decimal(0) for trade in day_trades), Decimal(0))
                )
                or Decimal("0.00"),
            )
        )
    return tuple(buckets)


def derive_wallet_stats(
    trades: list[TradeFact],
    *,
    now: datetime,
    days: int = DEFAULT_ACTIVITY_DAYS,
) -> WalletStats:
    """Reduce a wallet's trades into the ``/wallets/{address}/stats`` payload.

    Counts cover every trade supplied; ``daily_activity`` covers only the
    trailing ``days`` window. Both are reported so the caller can tell the
    difference between "inactive lately" and "never traded".
    """
    buy_count = sum(1 for trade in trades if trade.side == BUY)
    sell_count = sum(1 for trade in trades if trade.side == SELL)

    symbols: dict[str, str | None] = {}
    counts: Counter[str] = Counter()
    for trade in trades:
        counts[trade.mint] += 1
        if trade.symbol and not symbols.get(trade.mint):
            symbols[trade.mint] = trade.symbol

    most_traded: MostTradedToken | None = None
    if counts:
        # Tie-break on mint so the response is deterministic across calls.
        mint, count = min(counts.items(), key=lambda item: (-item[1], item[0]))
        most_traded = MostTradedToken(
            mint=mint, symbol=symbols.get(mint), trade_count=count
        )

    times = [trade.block_time for trade in trades]

    return WalletStats(
        trade_count=len(trades),
        buy_count=buy_count,
        sell_count=sell_count,
        buy_sell_ratio=safe_ratio(buy_count, sell_count),
        unique_tokens=len(counts),
        total_volume_usd=quantize_usd(
            sum((trade.usd_value or Decimal(0) for trade in trades), Decimal(0))
        )
        or Decimal("0.00"),
        most_traded_token=most_traded,
        daily_activity=build_activity_buckets(trades, now=now, days=days),
        window_days=days,
        first_trade_at=min(times) if times else None,
        last_trade_at=max(times) if times else None,
    )
