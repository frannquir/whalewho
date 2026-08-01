"""Token endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.deps import CandleLimitQuery, CursorQuery, LimitQuery, TokenServiceDep
from app.routers._docs import (
    FRESHNESS_NOTE,
    NOT_FOUND_RESPONSE,
    UNAVAILABLE_RESPONSE,
    VALIDATION_RESPONSE,
)
from app.schemas.common import Envelope, SolanaAddress
from app.schemas.tokens import Candle, Interval, TokenOverview, TokenSummary
from app.schemas.wallets import TradePage

router = APIRouter(prefix="/tokens", tags=["tokens"])

MintPath = Annotated[
    SolanaAddress,
    Path(
        description="SPL token mint address (base58, decodes to 32 bytes).",
        examples=["DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"],
    ),
]


@router.get(
    "/trending",
    response_model=Envelope[list[TokenSummary]],
    summary="Trending tokens",
    description=f"""
Currently trending Solana tokens, most notable first.

Resolution order is Birdeye (when `BIRDEYE_API_KEY` is set) then DexScreener,
falling back to fixtures. Note that DexScreener's trending list is derived from
its **boosted-tokens** feed, which carries no prices, so it is hydrated with a
second batch call; ranks are positional in that case.

`decimals` is `null` for DexScreener-sourced tokens — that API does not expose
on-chain decimals. It is filled in later if the same token is seen through
Birdeye or in a wallet's holdings.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_trending(
    service: TokenServiceDep,
    limit: LimitQuery = 20,
) -> Envelope[list[TokenSummary]]:
    result = await service.get_trending(limit)
    return result.to_envelope()


@router.get(
    "/{mint}",
    response_model=Envelope[TokenOverview],
    summary="Token overview",
    description=f"""
Full market detail for one token.

Resolution order is Birdeye then DexScreener, falling back to fixtures.

**Detail fields are provider-dependent.** `fdv_usd`, `holders`, `buys_24h`,
`sells_24h`, `primary_dex`, `pair_address`, `website`, and `twitter` are returned
when a provider answers directly. When `meta.cache_hit` is `true` the response is
assembled from the local cache, which intentionally stores only the core market
columns — those detail fields will be `null`. Core fields (price, market cap,
volume, 24h change) are always present.

Returns **404** only when every provider agrees the mint is unknown. If we hold a
previously-cached record, that is returned with `meta.stale: true` instead — a
stale price beats no answer.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **NOT_FOUND_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_token(mint: MintPath, service: TokenServiceDep) -> Envelope[TokenOverview]:
    result = await service.get_overview(mint)
    if result.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No provider has a record of mint {mint}.",
        )
    # Rebuilt from the narrowed payload rather than `result.to_envelope()`: the
    # service's result is `TokenOverview | None`, and that Optional must not
    # reach the response model. `data` is never null on a 200 for this route —
    # unresolvable mints leave via the 404 above — and the declared
    # `Envelope[TokenOverview]` is what the frontend generates its types from.
    return Envelope.of(result.data, result.meta)


@router.get(
    "/{mint}/candles",
    response_model=Envelope[list[Candle]],
    summary="Token OHLCV candles",
    description=f"""
Candlestick series for one token, **oldest bar first** so it can be plotted
directly.

Only Birdeye provides OHLCV, so without `BIRDEYE_API_KEY` this endpoint serves
fixture data. Fixture series are time-shifted so the newest bar is the current
interval boundary — otherwise a captured snapshot renders as an empty chart weeks
later. Such responses are marked `source: "snapshot"`, `stale: true`, and carry
`meta.snapshot_captured_at` with the real capture time.

`ts` is the bar's **open** time. The final bar is still forming and its close will
change on the next refresh.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_candles(
    mint: MintPath,
    service: TokenServiceDep,
    interval: Annotated[
        Interval,
        Query(description="Candle width.", examples=["1h"]),
    ] = Interval.H1,
    limit: CandleLimitQuery = 100,
) -> Envelope[list[Candle]]:
    result = await service.get_candles(mint, interval, limit)
    return result.to_envelope()


@router.get(
    "/{mint}/trades",
    response_model=Envelope[TradePage],
    summary="Recent trades for a token",
    description=f"""
Recent trades involving this token, newest first, cursor-paginated.

**Scope:** this is served entirely from the local cache. No provider offers a
"all trades for a mint" feed — Helius indexes swap history by *address* — so the
rows here are the ones accumulated from wallet lookups. An empty page is the
correct answer for a token whose holders nobody has queried yet; it is not an
error.

Pagination is keyset, never OFFSET. Pass `page_info.next_cursor` back as
`?cursor=`; a cursor encodes `(block_time, signature)` and is opaque.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_token_trades(
    mint: MintPath,
    service: TokenServiceDep,
    limit: LimitQuery = 50,
    cursor: CursorQuery = None,
) -> Envelope[TradePage]:
    result = await service.get_token_trades(mint, limit, cursor)
    return result.to_envelope()
