"""Adapter normalization, against captured upstream payloads.

An adapter has one job: turn a provider's JSON into this codebase's models
without losing or inventing anything. Each provider is tested for both ways that
goes wrong. **Silent misreads** — fields are asserted individually, especially
raw amounts and ``decimals``, because a mistyped key yields ``None`` rather than
an error and a wrong scale is off by a factor of a thousand while still looking
plausible. **Half-populated escapes** — a malformed body must raise
:class:`UpstreamError` so the registry falls through, never return an object
with some fields filled in that would then be cached and served as real.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx

from app.config import Settings
from app.domain.amounts import WRAPPED_SOL_MINT
from app.providers.base import UpstreamError
from app.providers.birdeye import BirdeyeProvider
from app.providers.dexscreener import DexScreenerProvider
from app.providers.helius import HeliusProvider
from tests.conftest import FakeClock
from tests.integration.test_registry import BIRDEYE, DEXSCREENER, MINT, budget_for

HELIUS = "https://mainnet.helius-rpc.com"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WALLET = "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY"
PAIR = "5zpyutJu9ee6jFymDGoK7F6S5Kczqtc9FomP3ueKuyA9"
SIGNATURE = "4jzQxVTaJ4Fe4Fct9y1aaT9hmVyEjpCqE2bL8JMnuLZbzHZwaL4kZZvNEZ6bEj6fGmiAdCPjmNQHCf8v99"


def helius(settings: Settings, clock: FakeClock) -> HeliusProvider:
    return HeliusProvider(settings, budget=budget_for("helius", HELIUS, clock))


def birdeye(settings: Settings, clock: FakeClock) -> BirdeyeProvider:
    return BirdeyeProvider(settings, budget=budget_for("birdeye", BIRDEYE, clock))


def dexscreener(settings: Settings, clock: FakeClock) -> DexScreenerProvider:
    return DexScreenerProvider(settings, budget=budget_for("dexscreener", DEXSCREENER, clock))


# ── Helius: wallet holdings (DAS) ───────────────────────────────────────────
DAS_RESPONSE: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": "1",
    "result": {
        "total": 2, "limit": 1000, "page": 1,
        "items": [
            {
                "interface": "FungibleToken", "id": USDC,
                "content": {"metadata": {"name": "USD Coin", "symbol": "USDC"},
                            "links": {"image": "https://example.org/usdc.png"}},
                "token_info": {
                    "balance": "12500000000", "decimals": 6, "symbol": "USDC",
                    "price_info": {"price_per_token": 0.999912, "total_price": 12498.9},
                },
            },
            # An NFT: no price feed, so it must not land in the portfolio total.
            {
                "interface": "V1_NFT", "id": "8x7bQwPKz5FvJmXk2NfDsRt4YhGcVbNmQpLrTsUvWxYz",
                "content": {"metadata": {"name": "Mad Lad #4021", "symbol": "MAD"}},
                "token_info": {"balance": "1", "decimals": 0},
            },
        ],
        "nativeBalance": {"lamports": 4821730000, "price_per_sol": 152.31, "total_price": 734.21},
    },
}


@respx.mock
async def test_helius_maps_das_assets_and_native_sol(
    live_settings: Settings, clock: FakeClock
) -> None:
    respx.post(f"{HELIUS}/").mock(return_value=httpx.Response(200, json=DAS_RESPONSE))

    holdings = await helius(live_settings, clock).get_wallet_holdings(WALLET)

    assert [holding.symbol for holding in holdings] == ["USDC", "SOL"]  # NFT dropped, value desc

    usdc = holdings[0]
    assert (usdc.mint, usdc.name, usdc.decimals) == (USDC, "USD Coin", 6)
    assert usdc.amount_raw == Decimal("12500000000")  # raw, exactly as reported
    assert usdc.amount == Decimal("12500")  # and scaled by decimals, not guessed
    assert usdc.price_usd == Decimal("0.99991200")
    assert usdc.value_usd == Decimal("12498.90")  # the provider's own total, to cents
    assert usdc.logo_uri == "https://example.org/usdc.png"

    sol = holdings[1]
    assert sol.mint == WRAPPED_SOL_MINT  # native SOL rides along as wrapped SOL
    assert sol.decimals == 9
    assert sol.amount_raw == Decimal("4821730000")
    assert sol.amount == Decimal("4.82173")
    assert sol.value_usd == Decimal("734.21")


# ── Helius: wallet trades (Enhanced Transactions) ───────────────────────────
SWAP_TRANSACTIONS: list[dict[str, Any]] = [
    {
        "signature": SIGNATURE,
        "timestamp": 1785324733,  # 2026-07-29T11:32:13Z
        "type": "SWAP",
        "source": "JUPITER",
        "events": {"swap": {
            "nativeInput": {"account": WALLET, "amount": "1500000000"},
            "nativeOutput": None,
            "tokenInputs": [],
            # A raw string amount beside its decimals: no float anywhere.
            "tokenOutputs": [{"userAccount": WALLET, "mint": USDC,
                              "rawTokenAmount": {"tokenAmount": "225500000", "decimals": 6}}],
        }},
    }
]


@respx.mock
async def test_helius_maps_a_swap_into_a_classified_trade_leg(
    live_settings: Settings, clock: FakeClock
) -> None:
    """1.5 SOL in, 225.5 USDC out: a buy, with both sides kept in raw units."""
    respx.get(f"{HELIUS}/v0/addresses/{WALLET}/transactions").mock(
        return_value=httpx.Response(200, json=SWAP_TRANSACTIONS)
    )

    page = await helius(live_settings, clock).get_wallet_trades(WALLET, limit=5, cursor=None)

    assert len(page.items) == 1
    trade = page.items[0]
    assert (trade.signature, trade.mint, trade.side, trade.decimals) == (
        SIGNATURE, USDC, "buy", 6
    )
    assert trade.amount_raw == Decimal("225500000")
    assert trade.amount == Decimal("225.5")
    assert trade.sol_amount_raw == Decimal("1500000000")
    assert trade.sol_amount == Decimal("1.5")
    assert trade.block_time == datetime(2026, 7, 29, 11, 32, 13, tzinfo=UTC)
    # A short upstream page is the end of history: nothing to paginate to.
    assert page.page_info.has_more is False
    assert page.page_info.next_cursor is None


@respx.mock
async def test_helius_rejects_a_json_rpc_error_carried_on_a_200(
    live_settings: Settings, clock: FakeClock
) -> None:
    """JSON-RPC reports failures with HTTP 200, so the status code proves nothing."""
    error = {"code": -32602, "message": "Invalid param: not a valid pubkey"}
    route = respx.post(f"{HELIUS}/").mock(
        return_value=httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "error": error})
    )
    provider = helius(live_settings, clock)

    with pytest.raises(UpstreamError, match="RPC error -32602"):
        await provider.get_wallet_holdings(WALLET)

    # Nothing was memoized on the way out: a failure must not become a cached
    # empty portfolio that every later request is then served from.
    with pytest.raises(UpstreamError):
        await provider.get_wallet_holdings(WALLET)
    assert route.call_count == 2


# ── Birdeye ─────────────────────────────────────────────────────────────────
BIRDEYE_OVERVIEW: dict[str, Any] = {
    "success": True,
    "data": {
        "address": MINT, "symbol": "Bonk", "name": "Bonk", "decimals": 5,
        "logoURI": "https://cdn.example.org/bonk.png",
        "price": 0.000002904, "priceChange24hPercent": -2.56,
        "v24hUSD": 622808.3612, "marketCap": 255575162.4, "liquidity": 112480.153,
        "fdv": 258096203.1, "supply": "88044588042416.34", "holder": 942381,
    },
}


@respx.mock
async def test_birdeye_maps_a_token_overview(live_settings: Settings, clock: FakeClock) -> None:
    """Including the two keys the trending route spells differently."""
    respx.get(f"{BIRDEYE}/defi/token_overview").mock(
        return_value=httpx.Response(200, json=BIRDEYE_OVERVIEW)
    )

    overview = await birdeye(live_settings, clock).get_token_overview(MINT)

    assert overview is not None
    assert (overview.mint, overview.symbol, overview.name) == (MINT, "Bonk", "Bonk")
    assert overview.decimals == 5
    assert overview.logo_uri == "https://cdn.example.org/bonk.png"
    assert overview.price_usd == Decimal("0.00000290")  # 8dp, HALF_UP
    assert overview.price_change_24h == Decimal("-2.56")
    assert overview.volume_24h_usd == Decimal("622808.36")  # v24hUSD, not volume24hUSD
    assert overview.market_cap_usd == Decimal("255575162.40")  # marketCap, not marketcap
    assert overview.liquidity_usd == Decimal("112480.15")
    assert overview.fdv_usd == Decimal("258096203.10")
    assert overview.total_supply == Decimal("88044588042416.34")
    assert overview.holders == 942381


@respx.mock
@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"success": False, "message": "Unauthorized"}, "Unauthorized"),
        ({"success": True}, "no data"),
        ({"success": True, "data": []}, "data to be an object"),
    ],
    ids=["soft-failure-on-200", "envelope-without-data", "data-of-the-wrong-type"],
)
async def test_birdeye_refuses_a_partial_envelope(
    live_settings: Settings, clock: FakeClock, payload: dict[str, Any], message: str
) -> None:
    """Birdeye reports soft failures inside a 200, so the envelope is the contract."""
    respx.get(f"{BIRDEYE}/defi/token_overview").mock(
        return_value=httpx.Response(200, json=payload)
    )

    with pytest.raises(UpstreamError, match=message):
        await birdeye(live_settings, clock).get_token_overview(MINT)


# ── DexScreener ─────────────────────────────────────────────────────────────
DEX_PAIRS: list[dict[str, Any]] = [
    # Deepest pool with the mint as base — the one that must win.
    {
        "chainId": "solana", "dexId": "raydium", "pairAddress": PAIR,
        "baseToken": {"address": MINT, "symbol": "Bonk", "name": "Bonk"},
        "quoteToken": {"address": WRAPPED_SOL_MINT, "symbol": "SOL"},
        "priceUsd": "0.000002904", "priceChange": {"h24": -2.56},
        "volume": {"h24": 622808.3612}, "liquidity": {"usd": 812480.15},
        "marketCap": 255575162.4, "fdv": 258096203.1,
        "txns": {"h24": {"buys": 8192, "sells": 9716}},
        "pairCreatedAt": 1671980424000,
        "info": {"imageUrl": "https://cdn.example.org/bonk.png",
                 "websites": [{"url": "https://bonk.example.org"}],
                 "socials": [{"type": "twitter", "url": "https://x.com/bonk_example"}]},
    },
    # Same token, thinner pool and a different price: must be ignored.
    {
        "chainId": "solana", "dexId": "orca", "priceUsd": "0.000003500",
        "baseToken": {"address": MINT, "symbol": "Bonk", "name": "Bonk"},
        "liquidity": {"usd": 12480.15},
    },
    # Deepest pool of all, but the mint is the *quote* side. Reading it would
    # report the price of USDC instead of the token that was asked for.
    {
        "chainId": "solana", "dexId": "raydium", "priceUsd": "1.0001",
        "baseToken": {"address": USDC, "symbol": "USDC", "name": "USD Coin"},
        "quoteToken": {"address": MINT, "symbol": "Bonk"},
        "liquidity": {"usd": 5000000.0},
    },
]


@respx.mock
async def test_dexscreener_prices_from_the_deepest_pool_the_mint_leads(
    live_settings: Settings, clock: FakeClock
) -> None:
    respx.get(f"{DEXSCREENER}/tokens/v1/solana/{MINT}").mock(
        return_value=httpx.Response(200, json=DEX_PAIRS)
    )

    overview = await dexscreener(live_settings, clock).get_token_overview(MINT)

    assert overview is not None
    assert overview.mint == MINT
    assert overview.price_usd == Decimal("0.00000290")
    assert overview.liquidity_usd == Decimal("812480.15")
    assert (overview.primary_dex, overview.pair_address) == ("raydium", PAIR)
    assert overview.price_change_24h == Decimal("-2.56")
    assert overview.volume_24h_usd == Decimal("622808.36")
    assert overview.market_cap_usd == Decimal("255575162.40")
    assert (overview.buys_24h, overview.sells_24h) == (8192, 9716)
    assert overview.website == "https://bonk.example.org"
    assert overview.twitter == "https://x.com/bonk_example"
    assert overview.pair_created_at == datetime(2022, 12, 25, 15, 0, 24, tzinfo=UTC)
    # DexScreener has no decimals field, and inventing one would corrupt every
    # raw amount later joined against this token.
    assert overview.decimals is None


@respx.mock
@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>502 Bad Gateway</html>"), "not valid JSON"),
        (httpx.Response(200, json="temporarily unavailable"), "unexpected pairs payload"),
    ],
    ids=["html-error-page", "json-scalar-instead-of-pairs"],
)
async def test_dexscreener_refuses_a_body_that_is_not_pairs(
    live_settings: Settings, clock: FakeClock, response: httpx.Response, message: str
) -> None:
    respx.get(f"{DEXSCREENER}/tokens/v1/solana/{MINT}").mock(return_value=response)

    with pytest.raises(UpstreamError, match=message):
        await dexscreener(live_settings, clock).get_token_overview(MINT)
