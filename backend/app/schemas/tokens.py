"""Token-facing models.

These double as the provider adapters' return types: an adapter's job is to map
its own JSON into these shapes, so the rest of the app never learns whether a
number came from Birdeye or DexScreener.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Amount, OptAmount, SolanaAddress


class Interval(StrEnum):
    """Candle intervals we expose.

    Deliberately a small set. Birdeye spells the longer ones with a capital
    unit (`1H`, `1D`); the adapter maps these values across, so clients only
    ever see this vocabulary.
    """

    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"

    @property
    def seconds(self) -> int:
        return {
            "1m": 60,
            "5m": 300,
            "15m": 900,
            "1h": 3600,
            "4h": 14400,
            "1d": 86400,
        }[self.value]


class TokenSummary(BaseModel):
    """A token as it appears in a list (trending, search results)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
                    "symbol": "Bonk",
                    "name": "Bonk",
                    "decimals": 5,
                    "logo_uri": "https://cdn.dexscreener.com/cms/images/bonk.png",
                    "price_usd": "0.000002904",
                    "price_change_24h": "-2.5600",
                    "volume_24h_usd": "622808.36",
                    "market_cap_usd": "255575162.00",
                    "liquidity_usd": "112480.15",
                    "rank": 1,
                }
            ]
        }
    )

    mint: SolanaAddress = Field(description="SPL token mint address; the canonical token id.")
    symbol: str | None = Field(default=None, description="Ticker, e.g. `Bonk`.")
    name: str | None = Field(default=None, description="Human-readable token name.")
    decimals: int | None = Field(
        default=None,
        ge=0,
        le=18,
        description=(
            "On-chain decimal precision, needed to interpret any raw amount. "
            "`null` when the serving provider does not report it — DexScreener "
            "does not, so a DexScreener-sourced token may omit it."
        ),
    )
    logo_uri: str | None = Field(default=None, description="Token logo URL.")
    price_usd: OptAmount = Field(
        default=None, description="Spot price in USD, as a decimal string."
    )
    price_change_24h: OptAmount = Field(
        default=None, description="24h price change in percent (`-2.56` means -2.56%)."
    )
    volume_24h_usd: OptAmount = Field(default=None, description="24h traded volume in USD.")
    market_cap_usd: OptAmount = Field(default=None, description="Market capitalisation in USD.")
    liquidity_usd: OptAmount = Field(
        default=None, description="Pooled liquidity in USD across the token's pairs."
    )
    rank: int | None = Field(
        default=None, description="1-based position in the trending list, when applicable."
    )


class TokenOverview(TokenSummary):
    """Full detail for a single token."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
                    "symbol": "Bonk",
                    "name": "Bonk",
                    "decimals": 5,
                    "logo_uri": "https://cdn.dexscreener.com/cms/images/bonk.png",
                    "price_usd": "0.000002904",
                    "price_change_24h": "-2.5600",
                    "volume_24h_usd": "622808.36",
                    "market_cap_usd": "255575162.00",
                    "liquidity_usd": "112480.15",
                    "fdv_usd": "258096203.00",
                    "holders": 942381,
                    "buys_24h": 8192,
                    "sells_24h": 9716,
                    "primary_dex": "orca",
                    "pair_address": "5zpyutJu9ee6jFymDGoK7F6S5Kczqtc9FomP3ueKuyA9",
                    "pair_created_at": "2022-12-25T15:00:24Z",
                }
            ]
        }
    )

    fdv_usd: OptAmount = Field(default=None, description="Fully diluted valuation in USD.")
    total_supply: OptAmount = Field(
        default=None, description="Total supply in whole tokens (already scaled by `decimals`)."
    )
    holders: int | None = Field(default=None, description="Holder count, when the provider has it.")
    buys_24h: int | None = Field(default=None, description="Buy transaction count over 24h.")
    sells_24h: int | None = Field(default=None, description="Sell transaction count over 24h.")
    primary_dex: str | None = Field(
        default=None, description="DEX of the deepest pair, e.g. `orca`, `raydium`."
    )
    pair_address: str | None = Field(
        default=None, description="Address of the deepest liquidity pair backing these numbers."
    )
    pair_created_at: datetime | None = Field(
        default=None, description="When that pair was first created."
    )
    website: str | None = Field(default=None, description="Project website, if published.")
    twitter: str | None = Field(default=None, description="Project X/Twitter URL, if published.")


class Candle(BaseModel):
    """One OHLCV bar. Prices are decimal strings; `ts` is the bar's open time."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "ts": "2026-07-29T11:00:00Z",
                    "interval": "1h",
                    "open": "0.00000292",
                    "high": "0.00000297",
                    "low": "0.00000289",
                    "close": "0.00000290",
                    "volume_usd": "24188.510",
                }
            ]
        }
    )

    ts: datetime = Field(description="UTC open time of the bar.")
    interval: Interval = Field(description="Bar width.")
    open: Amount = Field(description="Open price in USD.")
    high: Amount = Field(description="High price in USD.")
    low: Amount = Field(description="Low price in USD.")
    close: Amount = Field(description="Close price in USD.")
    volume_usd: OptAmount = Field(default=None, description="Volume traded during the bar, in USD.")
