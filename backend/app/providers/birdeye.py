"""Birdeye adapter — token overview, OHLCV, and trending.

Verified against the Birdeye docs (July 2026):

* Auth is the ``X-API-KEY`` header; the chain is selected with ``x-chain: solana``.
* ``GET /defi/token_overview?address=`` -> ``{"success": true, "data": {...}}``
* ``GET /defi/ohlcv?address=&type=&time_from=&time_to=`` ->
  ``{"data": {"items": [{"o","h","l","c","v","unixTime","address","type"}]}}``
  ``time_from``/``time_to`` are required unix *seconds*, and ``type`` uses capital
  units for hours and above (``1H``, ``4H``, ``1D``) — hence :data:`INTERVAL_MAP`.
* ``GET /defi/token_trending?sort_by=rank&sort_type=asc&offset=&limit=`` ->
  ``{"data": {"tokens": [...]}}`` with ``limit`` capped at 50.

Field-name trap, verified in the docs and handled below: the overview response
spells it ``marketCap`` and ``v24hUSD``/``priceChange24hPercent``, while the
trending response spells it ``marketcap`` (lower-case ``c``) and
``volume24hUSD``/``price24hChangePercent``. Reading the wrong key silently
yields ``None`` rather than an error, so each mapper names its own keys.
"""

from __future__ import annotations

import time
from typing import Any

from app.config import Settings
from app.domain.amounts import quantize_price, quantize_usd, to_decimal
from app.logging import get_logger
from app.providers.base import (
    CAP_TOKEN_OHLCV,
    CAP_TOKEN_OVERVIEW,
    CAP_TRENDING,
    BaseProvider,
    NotConfiguredError,
    UpstreamError,
)
from app.providers.budget import ProviderBudget
from app.schemas.tokens import Candle, Interval, TokenOverview, TokenSummary

logger = get_logger(__name__)

CHAIN = "solana"
MAX_TRENDING_LIMIT = 50
MAX_OHLCV_RECORDS = 1000

# Our public interval vocabulary -> Birdeye's `type` parameter.
INTERVAL_MAP: dict[str, str] = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1H",
    "4h": "4H",
    "1d": "1D",
}


def _unwrap(payload: Any, *, provider: str) -> dict[str, Any]:
    """Unwrap ``{"success": bool, "data": {...}}``.

    Birdeye returns HTTP 200 with ``success: false`` for some soft failures, so
    the envelope has to be checked explicitly — a 2xx is not enough.
    """
    if not isinstance(payload, dict):
        raise UpstreamError("expected a JSON object", provider=provider)
    if payload.get("success") is False:
        message = payload.get("message") or "upstream reported success=false"
        raise UpstreamError(str(message), provider=provider)
    data = payload.get("data")
    if data is None:
        raise UpstreamError("response contained no data", provider=provider)
    if not isinstance(data, dict):
        raise UpstreamError("expected data to be an object", provider=provider)
    return data


def map_overview(data: dict[str, Any]) -> TokenOverview | None:
    mint = data.get("address")
    if not isinstance(mint, str) or not mint:
        return None
    return TokenOverview(
        mint=mint,
        symbol=data.get("symbol"),
        name=data.get("name"),
        decimals=data.get("decimals"),
        logo_uri=data.get("logoURI"),
        price_usd=quantize_price(data.get("price")),
        price_change_24h=to_decimal(data.get("priceChange24hPercent")),
        volume_24h_usd=quantize_usd(data.get("v24hUSD")),
        market_cap_usd=quantize_usd(data.get("marketCap")),
        liquidity_usd=quantize_usd(data.get("liquidity")),
        fdv_usd=quantize_usd(data.get("fdv")),
        total_supply=to_decimal(data.get("supply")),
        holders=data.get("holder"),
    )


def map_trending_token(entry: dict[str, Any], *, rank: int) -> TokenSummary | None:
    mint = entry.get("address")
    if not isinstance(mint, str) or not mint:
        return None
    return TokenSummary(
        mint=mint,
        symbol=entry.get("symbol"),
        name=entry.get("name"),
        decimals=entry.get("decimals"),
        logo_uri=entry.get("logoURI"),
        price_usd=quantize_price(entry.get("price")),
        # Trending uses different casing than overview — see the module docstring.
        price_change_24h=to_decimal(entry.get("price24hChangePercent")),
        volume_24h_usd=quantize_usd(entry.get("volume24hUSD")),
        market_cap_usd=quantize_usd(entry.get("marketcap")),
        liquidity_usd=quantize_usd(entry.get("liquidity")),
        rank=entry.get("rank") if isinstance(entry.get("rank"), int) else rank,
    )


def map_candle(item: dict[str, Any], interval: Interval) -> Candle | None:
    open_price = quantize_price(item.get("o"))
    high = quantize_price(item.get("h"))
    low = quantize_price(item.get("l"))
    close = quantize_price(item.get("c"))
    unix_time = item.get("unixTime")

    # Checked one at a time rather than with `None in (...)`: the tuple form
    # tests the same values but leaves each of them Optional afterwards, so the
    # Candle below would be built from four possibly-None prices.
    if open_price is None or high is None or low is None or close is None:
        return None
    if not isinstance(unix_time, int | float):
        return None

    from datetime import UTC, datetime

    return Candle(
        ts=datetime.fromtimestamp(int(unix_time), tz=UTC),
        interval=interval,
        open=open_price,
        high=high,
        low=low,
        close=close,
        volume_usd=quantize_usd(item.get("v")),
    )


class BirdeyeProvider(BaseProvider):
    """Requires ``BIRDEYE_API_KEY``; the only source of candles."""

    name = "birdeye"
    requires_api_key = True
    supports = frozenset({CAP_TOKEN_OVERVIEW, CAP_TOKEN_OHLCV, CAP_TRENDING})

    def __init__(self, settings: Settings, *, budget: ProviderBudget | None = None) -> None:
        self._settings = settings
        self._api_key = settings.birdeye_api_key
        self.budget = budget or ProviderBudget(
            self.name,
            settings.limits_for(self.name),
            base_url=settings.birdeye_base_url,
            headers={
                "Accept": "application/json",
                "x-chain": CHAIN,
                **({"X-API-KEY": self._api_key} if self._api_key else {}),
            },
        )
        self._log = logger.bind(provider=self.name)

    async def aclose(self) -> None:
        await self.budget.aclose()

    def _require_key(self) -> None:
        if not self._api_key:
            raise NotConfiguredError("BIRDEYE_API_KEY is not set", provider=self.name)

    # ── Capabilities ────────────────────────────────────────────────────────
    async def get_token_overview(self, mint: str) -> TokenOverview | None:
        self._require_key()

        async def fetch() -> TokenOverview | None:
            payload = await self.budget.request_json(
                "token_overview", "GET", "/defi/token_overview", params={"address": mint}
            )
            return map_overview(_unwrap(payload, provider=self.name))

        value, _ = await self.budget.cached(f"overview:{mint}", fetch)
        return value

    async def get_token_ohlcv(self, mint: str, interval: str, limit: int) -> list[Candle]:
        self._require_key()

        resolved = Interval(interval)
        birdeye_type = INTERVAL_MAP[resolved.value]
        capped = max(1, min(limit, MAX_OHLCV_RECORDS))

        async def fetch() -> list[Candle]:
            # time_from/time_to are mandatory, so derive the window from the bar
            # width and the requested count. One extra bar of slack absorbs the
            # partially-formed current candle.
            now = int(time.time())
            time_from = now - resolved.seconds * (capped + 1)
            payload = await self.budget.request_json(
                "ohlcv",
                "GET",
                "/defi/ohlcv",
                params={
                    "address": mint,
                    "type": birdeye_type,
                    "time_from": time_from,
                    "time_to": now,
                    "currency": "usd",
                },
            )
            data = _unwrap(payload, provider=self.name)
            items = data.get("items")
            if not isinstance(items, list):
                raise UpstreamError("ohlcv payload had no items array", provider=self.name)

            candles = [
                candle
                for item in items
                if isinstance(item, dict) and (candle := map_candle(item, resolved)) is not None
            ]
            candles.sort(key=lambda candle: candle.ts)
            # Keep the most recent `capped` bars, still oldest-first.
            return candles[-capped:]

        value, _ = await self.budget.cached(f"ohlcv:{mint}:{resolved.value}:{capped}", fetch)
        return value

    async def get_trending_tokens(self, limit: int) -> list[TokenSummary]:
        self._require_key()
        capped = max(1, min(limit, MAX_TRENDING_LIMIT))

        async def fetch() -> list[TokenSummary]:
            payload = await self.budget.request_json(
                "token_trending",
                "GET",
                "/defi/token_trending",
                params={
                    "sort_by": "rank",
                    "sort_type": "asc",
                    "offset": 0,
                    "limit": capped,
                },
            )
            data = _unwrap(payload, provider=self.name)
            tokens = data.get("tokens")
            if not isinstance(tokens, list):
                raise UpstreamError("trending payload had no tokens array", provider=self.name)

            summaries: list[TokenSummary] = []
            for index, entry in enumerate(tokens, start=1):
                if not isinstance(entry, dict):
                    continue
                summary = map_trending_token(entry, rank=index)
                if summary is not None:
                    summaries.append(summary)
            return summaries[:capped]

        value, _ = await self.budget.cached(f"trending:{capped}", fetch)
        return value
