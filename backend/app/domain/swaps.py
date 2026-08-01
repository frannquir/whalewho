"""Swap side classification.

Turning a provider's swap event into "the wallet bought X" is the one piece of
genuine business logic in this service, so it lives here as pure functions over
plain dataclasses. Adapters are responsible for mapping their own JSON into
:class:`SwapEvent`; this module never sees a provider payload.

Convention: legs are described *from the wallet's point of view*.
  - ``token_inputs``  — tokens that left the wallet
  - ``token_outputs`` — tokens that arrived in the wallet
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from typing import Literal

from app.domain.amounts import is_sol_mint

# The two legal values, spelled as a Literal rather than `str`, so that a side
# built here cannot reach `schemas.wallets.Trade` (or the `side IN ('buy','sell')`
# CHECK constraint) as some third string. This is the single definition; the
# wallet schema re-exports it.
Side = Literal["buy", "sell"]

BUY: Side = "buy"
SELL: Side = "sell"


@dataclass(frozen=True, slots=True)
class SwapLeg:
    """One token moving in a swap, as a positive raw magnitude."""

    mint: str
    raw_amount: Decimal
    decimals: int


@dataclass(frozen=True, slots=True)
class SwapEvent:
    """A normalized swap, already scoped to a single wallet."""

    signature: str
    block_time: datetime
    wallet: str
    token_inputs: tuple[SwapLeg, ...] = ()
    token_outputs: tuple[SwapLeg, ...] = ()
    native_input_lamports: Decimal = field(default=Decimal(0))
    native_output_lamports: Decimal = field(default=Decimal(0))


@dataclass(frozen=True, slots=True)
class ClassifiedTrade:
    """One row destined for the ``trades`` table."""

    signature: str
    block_time: datetime
    mint: str
    side: Side
    amount_raw: Decimal
    sol_amount_raw: Decimal
    decimals: int


def _split_proportionally(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Apportion ``total`` across ``weights``, giving the remainder to the largest leg.

    A multi-hop route can deliver several tokens for one lump of SOL. Splitting
    by leg size keeps the sum exact, which matters because these are integer
    base units — dropping a lamport in rounding would make totals disagree.
    """
    if not weights:
        return []
    weight_sum = sum(weights)
    if weight_sum <= 0:
        # Degenerate: spread evenly rather than dividing by zero.
        share = (total / Decimal(len(weights))).to_integral_value(rounding=ROUND_DOWN)
        shares = [share] * len(weights)
    else:
        shares = [
            (total * weight / weight_sum).to_integral_value(rounding=ROUND_DOWN)
            for weight in weights
        ]

    remainder = total - sum(shares)
    if remainder:
        largest = max(range(len(shares)), key=lambda index: weights[index])
        shares[largest] += remainder
    return shares


def classify_swap(event: SwapEvent) -> list[ClassifiedTrade]:
    """Split a swap into per-token buy/sell rows.

    Rules, in order:

    1. SOL / wrapped-SOL legs are the *quote* asset, never a traded token.
    2. A token arriving in the wallet is a ``buy``; a token leaving is a ``sell``.
    3. The SOL attributed to a buy is the SOL that left the wallet, apportioned
       across the tokens received (and symmetrically for sells).
    4. Token-for-token swaps produce a sell of the outgoing token and a buy of
       the incoming one, both with ``sol_amount_raw = 0``.
    """
    bought = [leg for leg in event.token_outputs if not is_sol_mint(leg.mint)]
    sold = [leg for leg in event.token_inputs if not is_sol_mint(leg.mint)]

    # A wrapped-SOL leg is economically identical to a native transfer, so fold
    # it into the native totals instead of discarding it.
    sol_out = event.native_input_lamports + sum(
        (leg.raw_amount for leg in event.token_inputs if is_sol_mint(leg.mint)),
        Decimal(0),
    )
    sol_in = event.native_output_lamports + sum(
        (leg.raw_amount for leg in event.token_outputs if is_sol_mint(leg.mint)),
        Decimal(0),
    )

    trades: list[ClassifiedTrade] = []

    buy_shares = _split_proportionally(sol_out, [leg.raw_amount for leg in bought])
    for leg, sol_share in zip(bought, buy_shares, strict=True):
        trades.append(
            ClassifiedTrade(
                signature=event.signature,
                block_time=event.block_time,
                mint=leg.mint,
                side=BUY,
                amount_raw=leg.raw_amount,
                sol_amount_raw=sol_share,
                decimals=leg.decimals,
            )
        )

    sell_shares = _split_proportionally(sol_in, [leg.raw_amount for leg in sold])
    for leg, sol_share in zip(sold, sell_shares, strict=True):
        trades.append(
            ClassifiedTrade(
                signature=event.signature,
                block_time=event.block_time,
                mint=leg.mint,
                side=SELL,
                amount_raw=leg.raw_amount,
                sol_amount_raw=sol_share,
                decimals=leg.decimals,
            )
        )

    return trades


def trade_usd_value(
    trade: ClassifiedTrade,
    token_price_usd: Decimal | None,
    sol_price_usd: Decimal | None,
) -> Decimal | None:
    """Value a trade in USD.

    Prefers the token's own price; falls back to pricing the SOL leg, which is
    usually the more reliable number for an illiquid token.
    """
    from app.domain.amounts import lamports_to_sol, quantize_usd, raw_to_ui

    if token_price_usd is not None:
        return quantize_usd(raw_to_ui(trade.amount_raw, trade.decimals) * token_price_usd)
    if sol_price_usd is not None and trade.sol_amount_raw > 0:
        return quantize_usd(lamports_to_sol(trade.sol_amount_raw) * sol_price_usd)
    return None
