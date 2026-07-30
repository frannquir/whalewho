"""The registry's contract: degrade, never fail, and say so.

This is the architecture proof. Everything the design claims about resilience is
claimed *here*, so these five behaviours are asserted directly rather than
inferred from an endpoint happening to return 200:

* a fallthrough names both who answered and who was skipped;
* an outage across every live provider is still a 200 with fixture data;
* a capability a provider does not implement is skipped, not blamed;
* the breaker actually stops the traffic, and reopens the road afterwards;
* the token bucket delays and then proceeds, and refuses rather than hangs.

All time is injected (``clock``) and all HTTP is mocked (respx), so the timing
boundaries are asserted exactly and instantly instead of being slept past.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from app.config import ProviderLimits, Settings
from app.providers.base import (
    CAP_TOKEN_OHLCV,
    CAP_TOKEN_OVERVIEW,
    CAP_TRENDING,
    RateLimitedError,
)
from app.providers.birdeye import BirdeyeProvider
from app.providers.budget import ProviderBudget, TokenBucket
from app.providers.dexscreener import DexScreenerProvider
from app.providers.registry import ProviderRegistry
from app.schemas.meta import CircuitState
from tests.conftest import FakeClock

BIRDEYE = "https://public-api.birdeye.so"
DEXSCREENER = "https://api.dexscreener.com"
MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"

DEX_PAIR = {
    "chainId": "solana",
    "dexId": "raydium",
    "pairAddress": "5zpyutJu9ee6jFymDGoK7F6S5Kczqtc9FomP3ueKuyA9",
    "baseToken": {"address": MINT, "symbol": "Bonk", "name": "Bonk"},
    "priceUsd": "0.000002904",
    "liquidity": {"usd": 112480.15},
}

BIRDEYE_OHLCV = {
    "success": True,
    "data": {
        "items": [
            {"o": 0.00000292, "h": 0.00000297, "l": 0.00000289, "c": 0.0000029, "v": 24188.51,
             "unixTime": 1753786800, "address": MINT, "type": "1H"},
        ]
    },
}

BIRDEYE_TRENDING = {
    "success": True,
    "data": {"tokens": [{"address": MINT, "symbol": "Bonk", "price": 0.000002904, "rank": 1}]},
}


def budget_for(name: str, base_url: str, clock: FakeClock, **overrides: object) -> ProviderBudget:
    """A provider budget wired to the injected clock, with retries switched off.

    One HTTP attempt per operation is what makes a respx call count mean
    "the registry decided to call this provider", rather than "the retry policy
    happened to try three times".
    """
    limits = ProviderLimits(
        requests_per_second=1_000.0,
        burst=1_000,
        max_attempts=1,
        **overrides,  # type: ignore[arg-type]
    )
    return ProviderBudget(name, limits, base_url=base_url, clock=clock, sleep=clock.sleep)


def circuit_state(provider: BirdeyeProvider) -> CircuitState:
    """Read the breaker's state fresh, without narrowing it for the type checker."""
    return provider.budget.breaker.state


# ── Fallthrough ─────────────────────────────────────────────────────────────
@respx.mock
async def test_fallthrough_reports_who_answered_and_who_was_skipped(
    live_settings: Settings, clock: FakeClock
) -> None:
    """Birdeye 500s, DexScreener answers: the response must say exactly that."""
    birdeye = respx.get(f"{BIRDEYE}/defi/token_overview").mock(return_value=httpx.Response(500))
    dexscreener = respx.get(f"{DEXSCREENER}/tokens/v1/solana/{MINT}").mock(
        return_value=httpx.Response(200, json=[DEX_PAIR])
    )

    registry = ProviderRegistry(
        live_settings,
        providers=[
            BirdeyeProvider(live_settings, budget=budget_for("birdeye", BIRDEYE, clock)),
            DexScreenerProvider(
                live_settings, budget=budget_for("dexscreener", DEXSCREENER, clock)
            ),
        ],
    )

    resolution = await registry.resolve(CAP_TOKEN_OVERVIEW, MINT)

    assert resolution.source == "dexscreener"
    assert resolution.degraded_from == ["birdeye"]
    assert resolution.stale is False  # a live provider answered; only fixtures are stale
    assert resolution.value.mint == MINT
    assert birdeye.called and dexscreener.called


@respx.mock
async def test_total_outage_is_a_200_from_the_snapshot(
    live_client: httpx.AsyncClient, envelope_of
) -> None:
    """Every live provider down, end to end. The API must not surface a 5xx.

    Asserted through the real app rather than the registry, because "an upstream
    outage is never the caller's problem" is a promise about the HTTP response.
    """
    respx.route(host="public-api.birdeye.so").mock(return_value=httpx.Response(500))
    respx.route(host="api.dexscreener.com").mock(return_value=httpx.Response(503))

    response = await live_client.get("/api/v1/tokens/trending?limit=3")

    assert response.status_code == 200
    body = envelope_of(response)
    assert body["meta"]["source"] == "snapshot"
    assert body["meta"]["stale"] is True
    assert body["meta"]["degraded_from"] == ["birdeye", "dexscreener"]
    assert len(body["data"]) == 3


# ── Unsupported capabilities ────────────────────────────────────────────────
@respx.mock
async def test_unsupported_capability_is_skipped_without_blaming_the_provider(
    live_settings: Settings, clock: FakeClock
) -> None:
    """A routing typo must not look like an outage.

    DexScreener has no OHLCV endpoint. Listing it for candles is a config
    mistake, and the registry drops it from the chain — so it is never called, it
    never appears in ``degraded_from``, and above all it does not accumulate
    breaker failures that would later suppress the capabilities it *does* serve.
    """
    settings = live_settings.model_copy(
        update={
            "provider_order": {
                **live_settings.provider_order,
                CAP_TOKEN_OHLCV: ["dexscreener", "birdeye"],
            }
        }
    )
    dexscreener = DexScreenerProvider(
        settings, budget=budget_for("dexscreener", DEXSCREENER, clock)
    )
    birdeye = BirdeyeProvider(settings, budget=budget_for("birdeye", BIRDEYE, clock))

    dex_calls = respx.route(host="api.dexscreener.com").mock(return_value=httpx.Response(500))
    respx.get(f"{BIRDEYE}/defi/ohlcv").mock(return_value=httpx.Response(200, json=BIRDEYE_OHLCV))

    registry = ProviderRegistry(settings, providers=[dexscreener, birdeye])
    resolution = await registry.resolve(CAP_TOKEN_OHLCV, MINT, "1h", 5)

    assert resolution.source == "birdeye"
    assert resolution.degraded_from == []
    assert dexscreener.budget.breaker.consecutive_failures == 0
    assert not dex_calls.called


# ── Circuit breaker ─────────────────────────────────────────────────────────
@respx.mock
async def test_circuit_opens_after_five_failures_and_closes_after_the_cooldown(
    live_settings: Settings, clock: FakeClock
) -> None:
    """The sixth call must cost nothing — measured in requests, not in seconds."""
    route = respx.get(f"{BIRDEYE}/defi/token_trending").mock(return_value=httpx.Response(500))
    birdeye = BirdeyeProvider(
        live_settings,
        budget=budget_for(
            "birdeye", BIRDEYE, clock, circuit_failure_threshold=5, circuit_reset_seconds=60.0
        ),
    )
    registry = ProviderRegistry(live_settings, providers=[birdeye])
    breaker = birdeye.budget.breaker

    for _ in range(5):
        assert (await registry.resolve(CAP_TRENDING, 3)).source == "snapshot"
    assert route.call_count == 5
    assert circuit_state(birdeye) is CircuitState.OPEN

    assert (await registry.resolve(CAP_TRENDING, 3)).source == "snapshot"
    assert route.call_count == 5, "an open circuit still issued an HTTP request"
    assert birdeye.budget.metrics.circuit_rejections == 1

    clock.advance(60.0)
    assert circuit_state(birdeye) is CircuitState.HALF_OPEN
    route.mock(return_value=httpx.Response(200, json=BIRDEYE_TRENDING))

    assert (await registry.resolve(CAP_TRENDING, 3)).source == "birdeye"
    assert route.call_count == 6  # the half-open probe
    assert circuit_state(birdeye) is CircuitState.CLOSED
    assert breaker.consecutive_failures == 0


# ── Token bucket ────────────────────────────────────────────────────────────
async def test_token_bucket_delays_the_caller_rather_than_dropping_the_call(
    clock: FakeClock,
) -> None:
    """An exhausted bucket waits for a token; it does not fail the request.

    Two tokens at two per second: the third call is short by exactly one token,
    which is half a second of refill. It waits that long and then proceeds.
    """
    bucket = TokenBucket(rate=2.0, capacity=2, clock=clock, sleep=clock.sleep)

    assert await bucket.acquire() == 0.0
    assert await bucket.acquire() == 0.0

    assert await bucket.acquire() == pytest.approx(0.5)
    assert clock.slept == [0.5]


async def test_token_bucket_refuses_rather_than_waiting_past_max_wait(
    clock: FakeClock,
) -> None:
    """Past ``max_wait`` the answer is an error, not more latency.

    A queue that quietly grows is worse than a fallthrough: the registry can move
    to the next provider in microseconds, so a local wait longer than the ceiling
    is never the better trade.
    """
    bucket = TokenBucket(rate=1.0, capacity=1, clock=clock, sleep=clock.sleep)
    await bucket.acquire()

    with pytest.raises(RateLimitedError, match="local rate limit"):
        await bucket.acquire(max_wait=0.25)

    assert clock.total_slept == 0.0, "it slept before deciding the wait was too long"
