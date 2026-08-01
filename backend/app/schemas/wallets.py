"""Wallet-facing models."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.domain.swaps import Side
from app.schemas.common import Amount, OptAmount, PageInfo, SolanaAddress

__all__ = [
    "DailyActivityBucket",
    "Holding",
    "MostTradedToken",
    "Side",
    "Trade",
    "TradePage",
    "WalletStats",
    "WalletSummary",
]


class Holding(BaseModel):
    """One token position in a wallet.

    Both `amount_raw` and `amount` are returned: the raw integer is the value of
    record (it is what we store), and `amount` is the scaled convenience form so
    the frontend does not have to redo decimals math.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                    "symbol": "USDC",
                    "name": "USD Coin",
                    "decimals": 6,
                    "logo_uri": "https://example.org/usdc.png",
                    "amount_raw": "12500000000",
                    "amount": "12500",
                    "price_usd": "1.00000000",
                    "value_usd": "12500.00",
                }
            ]
        }
    )

    mint: SolanaAddress = Field(description="Mint address of the held token.")
    symbol: str | None = Field(default=None, description="Ticker.")
    name: str | None = Field(default=None, description="Token name.")
    decimals: int = Field(ge=0, le=18, description="Decimal precision used to scale `amount_raw`.")
    logo_uri: str | None = Field(default=None, description="Token logo URL.")
    amount_raw: Amount = Field(
        description="Balance in the token's smallest unit, as an integer string. Value of record."
    )
    amount: Amount = Field(description="`amount_raw` scaled by `decimals`, for display.")
    price_usd: OptAmount = Field(default=None, description="Unit price in USD.")
    value_usd: OptAmount = Field(
        default=None, description="`amount * price_usd`, rounded to cents. `null` if unpriced."
    )


class WalletSummary(BaseModel):
    """Headline numbers for one wallet."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "address": "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY",
                    "sol_balance_raw": "4821730000",
                    "sol_balance": "4.82173",
                    "total_value_usd": "18422.61",
                    "holdings_count": 7,
                    "top_holding_symbol": "USDC",
                    "holdings_fetched_at": "2026-07-29T12:00:00Z",
                    "trades_fetched_at": "2026-07-29T12:00:00Z",
                }
            ]
        }
    )

    address: SolanaAddress = Field(description="The wallet's base58 public key.")
    sol_balance_raw: Amount = Field(description="Native SOL balance in lamports (1 SOL = 1e9).")
    sol_balance: Amount = Field(description="Native SOL balance in whole SOL.")
    total_value_usd: OptAmount = Field(
        default=None, description="Sum of all priced holdings, including native SOL."
    )
    holdings_count: int = Field(description="Number of distinct priced token positions.")
    top_holding_symbol: str | None = Field(
        default=None, description="Symbol of the largest position by USD value."
    )
    holdings_fetched_at: datetime | None = Field(
        default=None, description="When holdings were last refreshed from a provider."
    )
    trades_fetched_at: datetime | None = Field(
        default=None, description="When trade history was last refreshed from a provider."
    )


class Trade(BaseModel):
    """One classified swap leg."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "signature": (
                        "4jzQxVTaJ4Fe4Fct9y1aaT9hmVyEjpCqE2bL8JMnuLZbzHZwaL4kZZvNEZ6bEj6f"
                        "GmiAdCPjmNQHCf8v994PAgDf"
                    ),
                    "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                    "symbol": "USDC",
                    "decimals": 6,
                    "side": "buy",
                    "amount_raw": "225500000",
                    "amount": "225.5",
                    "sol_amount_raw": "1500000000",
                    "sol_amount": "1.5",
                    "usd_value": "225.50",
                    "block_time": "2026-07-29T11:32:13Z",
                }
            ]
        }
    )

    signature: str = Field(description="Transaction signature the trade was parsed from.")
    mint: SolanaAddress = Field(description="Mint of the traded (non-SOL) token.")
    symbol: str | None = Field(default=None, description="Ticker of the traded token.")
    decimals: int = Field(ge=0, le=18, description="Decimals used to scale `amount_raw`.")
    side: Side = Field(
        description=(
            "`buy` when the token entered the wallet, `sell` when it left. SOL and "
            "wrapped SOL are treated as the quote asset, never as the traded token."
        )
    )
    amount_raw: Amount = Field(description="Token amount in smallest units.")
    amount: Amount = Field(description="Token amount scaled by `decimals`.")
    sol_amount_raw: Amount = Field(
        description=(
            "Lamports on the other side of the trade. `0` for token-for-token swaps, "
            "which have no SOL leg."
        )
    )
    sol_amount: Amount = Field(description="`sol_amount_raw` in whole SOL.")
    usd_value: OptAmount = Field(
        default=None, description="Notional USD value at the time we priced it."
    )
    block_time: datetime = Field(description="Block time, UTC. The primary sort key.")


class TradePage(BaseModel):
    """A cursor-paginated slice of trades."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [],
                    "page_info": {
                        "next_cursor": "MTc1Mzc5MDQwMDAwMDAwMHw0anpReFZUYUo0RmU",
                        "has_more": True,
                        "limit": 50,
                    },
                }
            ]
        }
    )

    items: list[Trade] = Field(description="Trades, newest first.")
    page_info: PageInfo = Field(description="Keyset pagination state.")


class DailyActivityBucket(BaseModel):
    day: date = Field(description="UTC calendar day.")
    trades: int = Field(description="Total trades that day.")
    buys: int = Field(description="Buys that day.")
    sells: int = Field(description="Sells that day.")
    volume_usd: Amount = Field(description="Summed USD notional that day.")


class MostTradedToken(BaseModel):
    mint: SolanaAddress = Field(description="Mint of the most frequently traded token.")
    symbol: str | None = Field(default=None, description="Its ticker.")
    trade_count: int = Field(description="How many trades touched it.")


class WalletStats(BaseModel):
    """Derived activity metrics. Computed in `app/domain/stats.py`, not in SQL."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "address": "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY",
                    "trade_count": 42,
                    "buy_count": 25,
                    "sell_count": 17,
                    "buy_sell_ratio": "1.4706",
                    "unique_tokens": 9,
                    "total_volume_usd": "38211.44",
                    "most_traded_token": {
                        "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                        "symbol": "USDC",
                        "trade_count": 12,
                    },
                    "window_days": 30,
                    "daily_activity": [
                        {
                            "day": "2026-07-29",
                            "trades": 3,
                            "buys": 2,
                            "sells": 1,
                            "volume_usd": "1204.55",
                        }
                    ],
                    "first_trade_at": "2026-06-02T08:11:04Z",
                    "last_trade_at": "2026-07-29T11:32:13Z",
                }
            ]
        }
    )

    address: SolanaAddress = Field(description="The wallet these stats describe.")
    trade_count: int = Field(description="Total trades known for this wallet.")
    buy_count: int = Field(description="How many were buys.")
    sell_count: int = Field(description="How many were sells.")
    buy_sell_ratio: OptAmount = Field(
        default=None,
        description=(
            "`buy_count / sell_count` to 4dp. `null` when there are no sells — the "
            "ratio is undefined, not infinite."
        ),
    )
    unique_tokens: int = Field(description="Distinct mints traded.")
    total_volume_usd: Amount = Field(description="Summed USD notional across all trades.")
    most_traded_token: MostTradedToken | None = Field(
        default=None, description="Highest trade count; ties break on mint for determinism."
    )
    window_days: int = Field(description="Length of the `daily_activity` window.")
    daily_activity: list[DailyActivityBucket] = Field(
        description=(
            "Exactly `window_days` zero-filled buckets, oldest first. Days with no "
            "trades are present with zeros so the series can be plotted directly."
        )
    )
    first_trade_at: datetime | None = Field(default=None, description="Earliest known trade.")
    last_trade_at: datetime | None = Field(default=None, description="Most recent known trade.")
