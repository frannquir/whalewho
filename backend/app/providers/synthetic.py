"""Deterministic gap-filling for the snapshot provider.

The committed fixtures cover a curated set of mints and wallets. A reviewer will
inevitably paste in some *other* valid address, and "valid input, empty response"
is a worse demo than "valid input, clearly-labelled snapshot data". So unknown
keys are filled from a seeded generator.

Two properties make this defensible rather than sloppy:

* **Deterministic.** The seed is a SHA-256 of the key, so the same mint always
  yields the same numbers — across processes and restarts, unlike ``hash()``,
  which is randomised per process. Screenshots stay reproducible.
* **Labelled.** Everything produced here is served with ``source: "snapshot"``
  and ``stale: true``, so no caller can mistake it for live market data.

This module is also reused by ``scripts/snapshot.py`` for capabilities that have
no keyless provider (candles, wallet data), so a fresh clone still ships a
complete fixture set.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from random import Random

from app.domain.amounts import (
    WRAPPED_SOL_MINT,
    lamports_to_sol,
    quantize_price,
    quantize_usd,
    raw_to_ui,
    ui_to_raw,
)
from app.schemas.tokens import Candle, Interval, TokenOverview, TokenSummary
from app.schemas.wallets import Holding, Side, Trade

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SOL_DECIMALS = 9
DEFAULT_SOL_PRICE = Decimal("172.40")


def seed_for(*parts: str) -> int:
    """Stable integer seed from string parts (``hash()`` is per-process salted)."""
    digest = hashlib.sha256("|".join(parts).encode()).digest()
    return int.from_bytes(digest[:8], "big")


def rng_for(*parts: str) -> Random:
    return Random(seed_for(*parts))


def fake_signature(rng: Random) -> str:
    """An 88-character base58 string, matching a real Solana signature's shape."""
    return "".join(rng.choice(_B58) for _ in range(88))


def align_to_interval(moment: datetime, interval: Interval) -> datetime:
    """Floor a timestamp to the interval boundary, as a real candle series is."""
    seconds = interval.seconds
    epoch = int(moment.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % seconds), tz=UTC)


def synth_candles(
    mint: str,
    interval: Interval,
    limit: int,
    *,
    anchor_price: Decimal,
    now: datetime | None = None,
) -> list[Candle]:
    """A seeded random walk of ``limit`` bars ending at the current boundary.

    The walk is generated as multiplicative returns and then rescaled so the
    final close lands exactly on ``anchor_price``. That keeps the chart
    consistent with the price the token endpoint reports — a chart whose last
    point disagrees with the headline price looks broken.
    """
    if limit <= 0 or anchor_price <= 0:
        return []

    rng = rng_for("candles", mint, interval.value)
    end = align_to_interval(now or datetime.now(UTC), interval)

    # Longer bars accumulate more variance.
    volatility = {"1m": 0.0015, "5m": 0.003, "15m": 0.006, "1h": 0.012, "4h": 0.025, "1d": 0.05}[
        interval.value
    ]

    closes: list[float] = []
    level = 1.0
    for _ in range(limit):
        level *= 1.0 + rng.gauss(0.0, volatility)
        level = max(level, 1e-9)
        closes.append(level)

    scale = float(anchor_price) / closes[-1]
    closes = [close * scale for close in closes]

    base_volume = float(anchor_price) * 10_000_000 * (interval.seconds / 3600)

    candles: list[Candle] = []
    previous_close = closes[0] / (1.0 + rng.gauss(0.0, volatility))
    for index, close in enumerate(closes):
        open_price = previous_close
        high = max(open_price, close) * (1.0 + abs(rng.gauss(0.0, volatility)))
        low = min(open_price, close) * (1.0 - abs(rng.gauss(0.0, volatility)))
        ts = end - timedelta(seconds=interval.seconds * (limit - 1 - index))

        candles.append(
            Candle(
                ts=ts,
                interval=interval,
                open=quantize_price(open_price) or Decimal(0),
                high=quantize_price(high) or Decimal(0),
                low=quantize_price(max(low, 0.0)) or Decimal(0),
                close=quantize_price(close) or Decimal(0),
                volume_usd=quantize_usd(base_volume * rng.uniform(0.4, 1.9)),
            )
        )
        previous_close = close
    return candles


def synth_holdings(
    address: str,
    tokens: list[TokenSummary],
    *,
    count: int | None = None,
) -> list[Holding]:
    """A plausible portfolio for ``address`` drawn from known tokens."""
    if not tokens:
        return []

    rng = rng_for("holdings", address)
    chosen = rng.sample(tokens, k=min(count or rng.randint(4, 7), len(tokens)))

    holdings: list[Holding] = []

    lamports = ui_to_raw(rng.uniform(0.8, 40.0), SOL_DECIMALS)
    holdings.append(
        Holding(
            mint=WRAPPED_SOL_MINT,
            symbol="SOL",
            name="Solana",
            decimals=SOL_DECIMALS,
            amount_raw=Decimal(lamports),
            amount=lamports_to_sol(lamports),
            price_usd=DEFAULT_SOL_PRICE,
            value_usd=quantize_usd(lamports_to_sol(lamports) * DEFAULT_SOL_PRICE),
        )
    )

    for token in chosen:
        if token.mint == WRAPPED_SOL_MINT:
            continue
        decimals = token.decimals if token.decimals is not None else 6
        price = token.price_usd
        if price is None or price <= 0:
            continue
        # Target a USD position size, then convert to raw units, so a $0.000003
        # token gets a believable multi-billion-unit balance.
        target_usd = Decimal(str(rng.uniform(150.0, 9_000.0)))
        amount_raw = ui_to_raw(target_usd / price, decimals)
        if amount_raw <= 0:
            continue
        holdings.append(
            Holding(
                mint=token.mint,
                symbol=token.symbol,
                name=token.name,
                decimals=decimals,
                logo_uri=token.logo_uri,
                amount_raw=Decimal(amount_raw),
                amount=raw_to_ui(amount_raw, decimals),
                price_usd=price,
                value_usd=quantize_usd(raw_to_ui(amount_raw, decimals) * price),
            )
        )

    holdings.sort(key=lambda holding: holding.value_usd or Decimal(0), reverse=True)
    return holdings


def synth_trades(
    address: str,
    tokens: list[TokenSummary],
    *,
    count: int = 60,
    days: int = 30,
    now: datetime | None = None,
) -> list[Trade]:
    """Seeded swap history spread over the trailing ``days``, newest first.

    Spread across the whole window on purpose: the ``/stats`` endpoint buckets by
    day, and history bunched into one afternoon would make that series useless
    for demoing.
    """
    if not tokens or count <= 0:
        return []

    rng = rng_for("trades", address)
    end = now or datetime.now(UTC)
    tradeable = [token for token in tokens if token.price_usd and token.price_usd > 0]
    if not tradeable:
        return []

    trades: list[Trade] = []
    for index in range(count):
        token = rng.choice(tradeable)
        decimals = token.decimals if token.decimals is not None else 6
        price = token.price_usd or Decimal("1")
        side: Side = "buy" if rng.random() < 0.58 else "sell"

        notional = Decimal(str(rng.uniform(40.0, 2_500.0)))
        amount_raw = ui_to_raw(notional / price, decimals)
        if amount_raw <= 0:
            continue
        sol_amount_raw = ui_to_raw(notional / DEFAULT_SOL_PRICE, SOL_DECIMALS)

        block_time = end - timedelta(
            seconds=rng.uniform(0, days * 86_400), microseconds=index
        )

        trades.append(
            Trade(
                signature=fake_signature(rng),
                mint=token.mint,
                symbol=token.symbol,
                decimals=decimals,
                side=side,
                amount_raw=Decimal(amount_raw),
                amount=raw_to_ui(amount_raw, decimals),
                sol_amount_raw=Decimal(sol_amount_raw),
                sol_amount=lamports_to_sol(sol_amount_raw),
                usd_value=quantize_usd(notional),
                block_time=block_time,
            )
        )

    trades.sort(key=lambda trade: (trade.block_time, trade.signature), reverse=True)
    return trades


def synth_overview_from_summary(summary: TokenSummary) -> TokenOverview:
    """Widen a summary into an overview with plausible detail fields."""
    rng = rng_for("overview", summary.mint)
    market_cap = summary.market_cap_usd
    return TokenOverview(
        **summary.model_dump(),
        fdv_usd=quantize_usd(market_cap * Decimal(str(rng.uniform(1.0, 1.35))))
        if market_cap
        else None,
        holders=rng.randint(1_200, 900_000),
        buys_24h=rng.randint(300, 12_000),
        sells_24h=rng.randint(300, 12_000),
        primary_dex=rng.choice(["orca", "raydium", "meteora", "pumpswap"]),
    )


def rescale_summary(summary: TokenSummary, mint: str) -> TokenSummary:
    """Re-key a template token onto ``mint`` with deterministically scaled numbers.

    Used when a caller asks for a mint the fixtures do not contain. Scaling the
    numbers (rather than echoing the template verbatim) means two unknown mints
    look like two different tokens.
    """
    rng = rng_for("rescale", mint)
    factor = Decimal(str(rng.uniform(0.35, 2.8)))

    def scaled(value: Decimal | None) -> Decimal | None:
        return quantize_usd(value * factor) if value is not None else None

    return summary.model_copy(
        update={
            "mint": mint,
            "price_usd": quantize_price(summary.price_usd * factor)
            if summary.price_usd is not None
            else None,
            "market_cap_usd": scaled(summary.market_cap_usd),
            "volume_24h_usd": scaled(summary.volume_24h_usd),
            "liquidity_usd": scaled(summary.liquidity_usd),
            "price_change_24h": Decimal(str(round(rng.uniform(-18.0, 24.0), 4))),
        }
    )
