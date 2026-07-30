#!/usr/bin/env python
"""Regenerate ``app/fixtures/`` from live providers.

    python -m scripts.snapshot                  # refresh everything it can
    python -m scripts.snapshot --limit 30       # capture a bigger trending list
    python -m scripts.snapshot --dry-run        # report, write nothing

Providers are called **directly**, never through the registry: the registry's last
resort is the fixture provider, so routing through it would let a failed capture
quietly rewrite a fixture with the fixture it already had.

Whatever the available credentials cover is captured live. Capabilities with no
keyless provider — candles (Birdeye only) and wallet data (Helius only) — are
filled with deterministic synthetic data when no key is present, and the script
says so on stdout. That is what keeps a fresh clone's demo complete: the committed
fixtures are always a full set, regardless of who ran this last.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

# Allow `python scripts/snapshot.py` as well as `python -m scripts.snapshot`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.domain.validators import is_valid_solana_address  # noqa: E402
from app.providers.base import ProviderError  # noqa: E402
from app.providers.birdeye import BirdeyeProvider  # noqa: E402
from app.providers.dexscreener import DexScreenerProvider  # noqa: E402
from app.providers.helius import HeliusProvider  # noqa: E402
from app.providers.synthetic import (  # noqa: E402
    synth_candles,
    synth_holdings,
    synth_overview_from_summary,
    synth_trades,
)
from app.schemas.tokens import Candle, Interval, TokenOverview, TokenSummary  # noqa: E402
from app.schemas.wallets import Holding, Trade  # noqa: E402

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "app" / "fixtures"

# Tokens always present in the fixture set, so the demo has recognisable names
# even if they are not trending on the day of capture.
ANCHOR_MINTS = [
    "So11111111111111111111111111111111111111112",  # Wrapped SOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",  # BONK
    "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",  # JUP
    "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr",  # POPCAT
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
]

# Wallets the fixtures cover explicitly. Any other address gets deterministic
# synthetic data at request time, so these are for a predictable demo, not a limit.
DEMO_WALLETS = [
    "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY",
    "GThUX1Atko4tqhN2NaiTazWSeFWMuiUvfFnyJyUghFMJ",
]

# Kept deliberately small: fixtures are committed, and the snapshot provider
# synthesizes any (mint, interval) it does not have, so capturing every
# combination would only trade repository weight for no extra demo value.
CANDLE_INTERVALS = [Interval.M15, Interval.H1, Interval.D1]
CANDLE_LIMIT = 120
CANDLE_TOKENS = 4


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        # Strings, so the exact decimal survives a JSON round trip.
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    raise TypeError(f"cannot serialise {type(value).__name__}")


def _dump(payload: dict[str, Any], path: Path, *, dry_run: bool) -> None:
    text = json.dumps(payload, indent=2, default=_json_default, sort_keys=False)
    if dry_run:
        print(f"  [dry-run] would write {path.name} ({len(text):,} bytes)")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    print(f"  wrote {path.name} ({len(text):,} bytes)")


def _model_list(models: list[Any]) -> list[dict[str, Any]]:
    return [model.model_dump(mode="python") for model in models]


class Capture:
    def __init__(self, settings: Settings, *, limit: int) -> None:
        self.settings = settings
        self.limit = limit
        self.captured_at = datetime.now(UTC)
        self.notes: list[str] = []

        self.dexscreener = DexScreenerProvider(settings)
        self.birdeye = BirdeyeProvider(settings) if settings.birdeye_api_key else None
        self.helius = HeliusProvider(settings) if settings.helius_api_key else None

    async def aclose(self) -> None:
        for provider in (self.dexscreener, self.birdeye, self.helius):
            if provider is not None:
                await provider.aclose()

    def note(self, message: str) -> None:
        self.notes.append(message)
        print(f"  ! {message}")

    # ── Trending ────────────────────────────────────────────────────────────
    async def trending(self) -> list[TokenSummary]:
        for provider in (self.birdeye, self.dexscreener):
            if provider is None:
                continue
            try:
                tokens = await provider.get_trending_tokens(self.limit)
            except ProviderError as exc:
                self.note(f"trending via {provider.name} failed: {exc.reason}")
                continue
            if tokens:
                print(f"  trending: {len(tokens)} tokens from {provider.name}")
                return tokens
            self.note(f"trending via {provider.name} returned nothing")
        self.note("no provider produced a trending list; keeping the existing fixture")
        return []

    # ── Overviews ───────────────────────────────────────────────────────────
    async def overviews(self, mints: list[str]) -> dict[str, TokenOverview]:
        captured: dict[str, TokenOverview] = {}
        for mint in mints:
            for provider in (self.birdeye, self.dexscreener):
                if provider is None:
                    continue
                try:
                    overview = await provider.get_token_overview(mint)
                except ProviderError as exc:
                    self.note(f"overview {mint[:8]} via {provider.name}: {exc.reason}")
                    continue
                if overview is not None:
                    captured[mint] = overview
                    break
        print(f"  overviews: {len(captured)}/{len(mints)} captured live")
        return captured

    # ── Candles ─────────────────────────────────────────────────────────────
    async def candles(
        self, mints: list[str], overviews: dict[str, TokenOverview]
    ) -> dict[str, dict[str, list[Candle]]]:
        series: dict[str, dict[str, list[Candle]]] = {}
        synthesized = 0

        for mint in mints:
            per_interval: dict[str, list[Candle]] = {}
            for interval in CANDLE_INTERVALS:
                bars: list[Candle] = []
                if self.birdeye is not None:
                    try:
                        bars = await self.birdeye.get_token_ohlcv(
                            mint, interval.value, CANDLE_LIMIT
                        )
                    except ProviderError as exc:
                        self.note(
                            f"ohlcv {mint[:8]} {interval.value}: {exc.reason}"
                        )
                if not bars:
                    anchor = overviews.get(mint)
                    price = anchor.price_usd if anchor else None
                    if price is None or price <= 0:
                        continue
                    bars = synth_candles(
                        mint, interval, CANDLE_LIMIT, anchor_price=price, now=self.captured_at
                    )
                    synthesized += 1
                if bars:
                    per_interval[interval.value] = bars
            if per_interval:
                series[mint] = per_interval

        if synthesized:
            self.note(
                f"{synthesized} candle series synthesized "
                "(no BIRDEYE_API_KEY - Birdeye is the only OHLCV source)"
            )
        print(f"  candles: {len(series)} tokens x up to {len(CANDLE_INTERVALS)} intervals")
        return series

    # ── Wallets ─────────────────────────────────────────────────────────────
    async def wallets(
        self, universe: list[TokenSummary]
    ) -> tuple[dict[str, list[Holding]], dict[str, list[Trade]]]:
        holdings: dict[str, list[Holding]] = {}
        trades: dict[str, list[Trade]] = {}
        synthesized = False

        for address in DEMO_WALLETS:
            if not is_valid_solana_address(address):
                self.note(f"skipping invalid demo wallet {address}")
                continue

            wallet_holdings: list[Holding] = []
            wallet_trades: list[Trade] = []

            if self.helius is not None:
                try:
                    wallet_holdings = await self.helius.get_wallet_holdings(address)
                except ProviderError as exc:
                    self.note(f"holdings {address[:8]}: {exc.reason}")
                try:
                    page = await self.helius.get_wallet_trades(address, 100, None)
                    wallet_trades = page.items
                except ProviderError as exc:
                    self.note(f"trades {address[:8]}: {exc.reason}")

            if not wallet_holdings:
                wallet_holdings = synth_holdings(address, universe)
                synthesized = True
            if not wallet_trades:
                wallet_trades = synth_trades(
                    address, universe, count=80, now=self.captured_at
                )
                synthesized = True

            holdings[address] = wallet_holdings
            trades[address] = wallet_trades

        if synthesized:
            self.note(
                "wallet data synthesized (no HELIUS_API_KEY - Helius is the only "
                "wallet source)"
            )
        print(f"  wallets: {len(holdings)} captured")
        return holdings, trades


async def run(limit: int, *, dry_run: bool) -> int:
    # Force live mode: demo mode would disable every credentialed provider, and
    # capturing a snapshot is exactly when we do want to hit the network.
    settings = Settings(demo_mode=False)

    print("Capturing provider snapshot")
    print(f"  birdeye: {'configured' if settings.birdeye_api_key else 'no key'}")
    print(f"  helius:  {'configured' if settings.helius_api_key else 'no key'}")
    print("  dexscreener: keyless\n")

    capture = Capture(settings, limit=limit)
    try:
        trending = await capture.trending()

        # Anchors first so the fixture set always contains recognisable tokens.
        mints = list(ANCHOR_MINTS)
        for summary in trending:
            if summary.mint not in mints:
                mints.append(summary.mint)

        overviews = await capture.overviews(mints)

        # Fall back to the trending entry for anchors no provider detailed.
        by_mint = {summary.mint: summary for summary in trending}
        for mint in mints:
            if mint in overviews:
                continue
            summary = by_mint.get(mint)
            if summary is not None:
                overviews[mint] = synth_overview_from_summary(summary)

        if not trending:
            # Keep the file non-empty so the fallback chain always terminates.
            trending = [
                TokenSummary.model_validate(overview.model_dump())
                for overview in list(overviews.values())[:limit]
            ]
            for rank, summary in enumerate(trending, start=1):
                summary.rank = rank

        universe = [
            TokenSummary.model_validate(overview.model_dump())
            for overview in overviews.values()
            if overview.price_usd
        ]

        candle_mints = [mint for mint in mints if mint in overviews][:CANDLE_TOKENS]
        series = await capture.candles(candle_mints, overviews)
        holdings, trades = await capture.wallets(universe)
    finally:
        await capture.aclose()

    stamp = capture.captured_at
    meta = {
        "captured_at": stamp,
        "generator": "scripts/snapshot.py",
        "notes": capture.notes,
    }

    print("\nWriting fixtures")
    _dump(
        {**meta, "tokens": _model_list(trending)},
        FIXTURES_DIR / "trending.json",
        dry_run=dry_run,
    )
    _dump(
        {
            **meta,
            "tokens": {
                mint: overview.model_dump(mode="python")
                for mint, overview in overviews.items()
            },
        },
        FIXTURES_DIR / "tokens.json",
        dry_run=dry_run,
    )
    _dump(
        {
            **meta,
            "series": {
                mint: {interval: _model_list(bars) for interval, bars in by_interval.items()}
                for mint, by_interval in series.items()
            },
        },
        FIXTURES_DIR / "candles.json",
        dry_run=dry_run,
    )
    _dump(
        {**meta, "wallets": {addr: _model_list(rows) for addr, rows in holdings.items()}},
        FIXTURES_DIR / "wallet_holdings.json",
        dry_run=dry_run,
    )
    _dump(
        {**meta, "wallets": {addr: _model_list(rows) for addr, rows in trades.items()}},
        FIXTURES_DIR / "wallet_trades.json",
        dry_run=dry_run,
    )

    print(f"\nDone. captured_at={stamp.isoformat()}")
    if capture.notes:
        print(f"{len(capture.notes)} note(s) recorded in the fixture metadata.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=20, help="How many trending tokens to capture."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Report what would be written, write nothing."
    )
    args = parser.parse_args()
    return asyncio.run(run(args.limit, dry_run=args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
