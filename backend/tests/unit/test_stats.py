"""Derived wallet statistics: pure reductions over a trade list.

Three things get their own tests rather than being asserted only through the
full reduction: the buy/sell ratio's ``None``-vs-``0`` distinction (undefined is
not the same as zero), the deterministic tie-break on multi-traded tokens, and
the daily-activity bucketing — fixed-length, zero-filled, and bucketed by UTC
calendar day regardless of what timezone a caller's clock thinks it is.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.stats import TradeFact, build_activity_buckets, derive_wallet_stats
from app.domain.swaps import BUY, SELL, Side

NOW = datetime(2026, 7, 15, 12, 30, 45, tzinfo=UTC)


def trade(
    mint: str,
    side: Side,
    *,
    when: datetime = NOW,
    usd: str | None = None,
    symbol: str | None = None,
) -> TradeFact:
    return TradeFact(
        mint=mint,
        side=side,
        block_time=when,
        usd_value=Decimal(usd) if usd is not None else None,
        symbol=symbol,
    )


# ── buy_sell_ratio: undefined vs. zero ───────────────────────────────────────
def test_ratio_is_none_with_zero_trades() -> None:
    assert derive_wallet_stats([], now=NOW).buy_sell_ratio is None


def test_ratio_is_none_when_every_trade_is_a_buy() -> None:
    """0 sells makes the ratio undefined, not infinite."""
    trades = [trade("A", BUY), trade("A", BUY)]
    assert derive_wallet_stats(trades, now=NOW).buy_sell_ratio is None


def test_ratio_is_zero_when_every_trade_is_a_sell() -> None:
    """0 buys over >0 sells is a real ratio of zero, not undefined."""
    stats = derive_wallet_stats([trade("A", SELL)], now=NOW)
    assert stats.buy_sell_ratio == Decimal("0.0000")


def test_ratio_of_mixed_trades() -> None:
    trades = [trade("A", BUY)] * 3 + [trade("A", SELL)]
    assert derive_wallet_stats(trades, now=NOW).buy_sell_ratio == Decimal("3.0000")


# ── Unique token counting ───────────────────────────────────────────────────
def test_unique_tokens_counts_distinct_mints_not_trades() -> None:
    trades = [trade("A", BUY), trade("A", SELL), trade("B", BUY)]
    stats = derive_wallet_stats(trades, now=NOW)
    assert stats.unique_tokens == 2
    assert stats.trade_count == 3


# ── Most-traded-token tie-breaking ──────────────────────────────────────────
def test_most_traded_token_is_the_highest_count() -> None:
    trades = [trade("A", BUY)] * 3 + [trade("B", BUY)]
    stats = derive_wallet_stats(trades, now=NOW)
    assert stats.most_traded_token is not None
    assert (stats.most_traded_token.mint, stats.most_traded_token.trade_count) == ("A", 3)


def test_a_tie_in_trade_count_breaks_on_the_lexicographically_smaller_mint() -> None:
    """Ties are broken on mint, not insertion order, so the answer is stable
    across calls even if the trade list arrives in a different order."""
    trades = [trade("ZZZ", BUY), trade("ZZZ", BUY), trade("AAA", SELL), trade("AAA", SELL)]
    stats = derive_wallet_stats(trades, now=NOW)
    assert stats.most_traded_token is not None
    assert stats.most_traded_token.mint == "AAA"


def test_most_traded_token_carries_the_first_seen_symbol() -> None:
    trades = [trade("A", BUY, symbol="BONK"), trade("A", SELL, symbol=None)]
    stats = derive_wallet_stats(trades, now=NOW)
    assert stats.most_traded_token is not None
    assert stats.most_traded_token.symbol == "BONK"


def test_most_traded_token_is_none_with_no_trades() -> None:
    assert derive_wallet_stats([], now=NOW).most_traded_token is None


# ── Daily activity bucketing ─────────────────────────────────────────────────
def test_bucket_count_always_equals_the_requested_window() -> None:
    for days in (1, 7, 30, 90):
        assert len(build_activity_buckets([], now=NOW, days=days)) == days


def test_days_with_no_trades_are_present_as_zero_not_omitted() -> None:
    buckets = build_activity_buckets([], now=NOW, days=5)
    assert all((b.trades, b.buys, b.sells) == (0, 0, 0) for b in buckets)
    assert all(b.volume_usd == Decimal("0.00") for b in buckets)


def test_buckets_are_oldest_first_and_end_on_today() -> None:
    buckets = build_activity_buckets([], now=NOW, days=3)
    assert [b.day for b in buckets] == [
        (NOW - timedelta(days=2)).date(),
        (NOW - timedelta(days=1)).date(),
        NOW.date(),
    ]


def test_a_trade_lands_in_its_utc_calendar_day_bucket() -> None:
    trades = [trade("A", BUY, when=NOW - timedelta(days=1))]
    buckets = build_activity_buckets(trades, now=NOW, days=3)
    by_day = {b.day: b for b in buckets}
    assert by_day[(NOW - timedelta(days=1)).date()].trades == 1
    assert by_day[NOW.date()].trades == 0


@pytest.mark.parametrize(
    ("moment", "expected_day"),
    [
        pytest.param(
            datetime(2026, 7, 14, 23, 59, 59, tzinfo=UTC), "2026-07-14", id="just-before-midnight"
        ),
        pytest.param(
            datetime(2026, 7, 15, 0, 0, 1, tzinfo=UTC), "2026-07-15", id="just-after-midnight"
        ),
    ],
)
def test_bucket_boundary_is_utc_midnight(moment: datetime, expected_day: str) -> None:
    """A trade one second on either side of UTC midnight must fall in different
    buckets — the boundary is a UTC calendar day, not a 24h rolling window."""
    buckets = build_activity_buckets(
        [trade("A", BUY, when=moment)],
        now=datetime(2026, 7, 15, 12, 0, 0, tzinfo=UTC),
        days=3,
    )
    traded_days = [b.day.isoformat() for b in buckets if b.trades]
    assert traded_days == [expected_day]


def test_buy_sell_and_volume_are_counted_per_bucket() -> None:
    trades = [
        trade("A", BUY, when=NOW, usd="100.00"),
        trade("A", SELL, when=NOW, usd="50.50"),
    ]
    (bucket,) = build_activity_buckets(trades, now=NOW, days=1)
    assert (bucket.trades, bucket.buys, bucket.sells) == (2, 1, 1)
    assert bucket.volume_usd == Decimal("150.50")


def test_days_returns_no_buckets() -> None:
    assert build_activity_buckets([], now=NOW, days=0) == ()
