"""Wallet endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.deps import CursorQuery, LimitQuery, WalletServiceDep
from app.routers._docs import (
    FRESHNESS_NOTE,
    UNAVAILABLE_RESPONSE,
    VALIDATION_RESPONSE,
)
from app.schemas.common import Envelope, SolanaAddress
from app.schemas.wallets import Holding, TradePage, WalletStats, WalletSummary

router = APIRouter(prefix="/wallets", tags=["wallets"])

AddressPath = Annotated[
    SolanaAddress,
    Path(
        description="Wallet address (base58, decodes to 32 bytes).",
        examples=["86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY"],
    ),
]


@router.get(
    "/{address}",
    response_model=Envelope[WalletSummary],
    summary="Wallet summary",
    description=f"""
Headline portfolio numbers for one wallet: native SOL balance, total USD value,
and position count.

Derived from the same holdings data as `/holdings`, so the two endpoints cannot
disagree. `total_value_usd` sums only *priced* positions and is `null` when none
of them could be priced — it is never silently reported as `0`.

All wallet data comes from Helius, so without `HELIUS_API_KEY` this serves
fixtures. Unknown-but-valid addresses get deterministic snapshot data rather than
an empty response, so the endpoint always demonstrates its shape; those responses
are marked `source: "snapshot"`.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_wallet(address: AddressPath, service: WalletServiceDep) -> Envelope[WalletSummary]:
    result = await service.get_summary(address)
    return result.to_envelope()


@router.get(
    "/{address}/holdings",
    response_model=Envelope[list[Holding]],
    summary="Wallet holdings",
    description=f"""
Every token position in the wallet, **sorted by USD value descending**. Unpriced
positions sort last rather than being dropped, so the list stays complete.

Native SOL is included as a position keyed by the wrapped-SOL mint
(`So1111...1112`), because users expect SOL in their portfolio total.

NFTs are excluded: this is a market-analytics API, and a 1-of-1 with no price feed
would land in the total as a zero.

Each holding reports both `amount_raw` (integer, smallest unit — the value of
record) and `amount` (scaled by `decimals`). Amounts are strings to preserve
precision beyond a JS `number`.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_holdings(
    address: AddressPath, service: WalletServiceDep
) -> Envelope[list[Holding]]:
    result = await service.get_holdings(address)
    return result.to_envelope()


@router.get(
    "/{address}/trades",
    response_model=Envelope[TradePage],
    summary="Wallet trade history",
    description=f"""
The wallet's swap history, newest first, cursor-paginated.

Each row is one **leg** of a swap: a transaction that trades two tokens produces a
`sell` row and a `buy` row sharing a signature. SOL and wrapped SOL are treated as
the quote asset and never appear as the traded token — `sol_amount_raw` carries
that side, and is `0` for token-for-token swaps.

`limit` is applied at **transaction** granularity when reading live from Helius, so
a multi-leg swap is never split across a page boundary; a page may therefore
contain slightly more than `limit` rows. Splitting would silently drop the
remaining legs, since the next page resumes after that signature.

Pagination is keyset, never OFFSET: pass `page_info.next_cursor` back as
`?cursor=`. A malformed cursor returns 422.

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_trades(
    address: AddressPath,
    service: WalletServiceDep,
    limit: LimitQuery = 50,
    cursor: CursorQuery = None,
) -> Envelope[TradePage]:
    result = await service.get_trades(address, limit, cursor)
    return result.to_envelope()


@router.get(
    "/{address}/stats",
    response_model=Envelope[WalletStats],
    summary="Derived wallet statistics",
    description=f"""
Activity metrics derived from the wallet's trade history: trade count, buy/sell
split, distinct tokens traded, most-traded token, and a daily activity series.

Computed in pure Python (`app/domain/stats.py`), not in SQL, which keeps the
arithmetic unit-tested and independent of the database being reachable.

Notes on the numbers:

* `daily_activity` always contains exactly `window_days` (30) buckets, **oldest
  first**, zero-filled. Days with no trades are present with zeros so the series
  can be plotted without gap handling.
* `buy_sell_ratio` is `null` when there are no sells — the ratio is undefined,
  not infinite. Use `buy_count`/`sell_count` directly if you need to distinguish.
* `most_traded_token` breaks ties on mint, so the value is stable across calls.
* Counts cover all known trades; `daily_activity` covers only the 30-day window.
  Compare them to tell "inactive lately" from "never traded".

{FRESHNESS_NOTE}
""",
    responses={**VALIDATION_RESPONSE, **UNAVAILABLE_RESPONSE},
)
async def get_stats(
    address: AddressPath,
    service: WalletServiceDep,
    days: Annotated[
        int,
        Query(
            ge=1,
            le=90,
            description="Length of the daily-activity window, in days.",
            examples=[30],
        ),
    ] = 30,
) -> Envelope[WalletStats]:
    result = await service.get_stats(address, days=days)
    return result.to_envelope()
