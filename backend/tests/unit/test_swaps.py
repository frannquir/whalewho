"""Swap side classification: the one piece of real business logic in this service.

Every branch of :func:`classify_swap` is exercised: token-for-token (no SOL
leg at all), a single-token buy/sell, a multi-leg swap where one lump of SOL
pays for several tokens, wrapped SOL folded into the native totals, and the
degenerate zero-weight split. :func:`_split_proportionally`'s remainder rule
(give it to the largest leg, first on a tie) is asserted directly, since a
dropped or duplicated lamport there would silently make totals disagree.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.domain.amounts import WRAPPED_SOL_MINT
from app.domain.swaps import BUY, SELL, SwapEvent, SwapLeg, classify_swap

WALLET = "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY"
WHEN = datetime(2026, 7, 29, tzinfo=UTC)


def leg(mint: str, amount: int, decimals: int = 6) -> SwapLeg:
    return SwapLeg(mint=mint, raw_amount=Decimal(amount), decimals=decimals)


def event(
    *,
    token_inputs: tuple[SwapLeg, ...] = (),
    token_outputs: tuple[SwapLeg, ...] = (),
    native_input_lamports: Decimal = Decimal(0),
    native_output_lamports: Decimal = Decimal(0),
) -> SwapEvent:
    return SwapEvent(
        signature="sig",
        block_time=WHEN,
        wallet=WALLET,
        token_inputs=token_inputs,
        token_outputs=token_outputs,
        native_input_lamports=native_input_lamports,
        native_output_lamports=native_output_lamports,
    )


# ── Single-leg buy / sell ───────────────────────────────────────────────────
def test_a_single_token_bought_with_native_sol() -> None:
    trades = classify_swap(event(token_outputs=(leg("A", 100),), native_input_lamports=Decimal(50)))
    assert len(trades) == 1
    assert (trades[0].mint, trades[0].side) == ("A", BUY)
    assert (trades[0].amount_raw, trades[0].sol_amount_raw) == (Decimal(100), Decimal(50))


def test_a_single_token_sold_for_native_sol() -> None:
    trades = classify_swap(event(token_inputs=(leg("A", 100),), native_output_lamports=Decimal(50)))
    assert len(trades) == 1
    assert (trades[0].mint, trades[0].side) == ("A", SELL)
    assert (trades[0].amount_raw, trades[0].sol_amount_raw) == (Decimal(100), Decimal(50))


# ── Token-for-token: no SOL leg exists ──────────────────────────────────────
def test_token_for_token_produces_a_sell_and_a_buy_with_zero_sol() -> None:
    trades = classify_swap(event(token_inputs=(leg("A", 100),), token_outputs=(leg("B", 50),)))
    by_mint = {t.mint: t for t in trades}
    assert by_mint["A"].side == SELL
    assert by_mint["B"].side == BUY
    assert all(t.sol_amount_raw == 0 for t in trades)


# ── Wrapped SOL is the quote asset, never the traded token ──────────────────
def test_wrapped_sol_input_is_folded_into_native_and_not_traded() -> None:
    trades = classify_swap(
        event(
            token_inputs=(leg(WRAPPED_SOL_MINT, 500, decimals=9),),
            token_outputs=(leg("B", 20),),
        )
    )
    assert len(trades) == 1  # the wrapped-SOL leg produced no trade of its own
    assert trades[0].mint == "B"
    assert trades[0].side == BUY
    assert trades[0].sol_amount_raw == Decimal(500)


def test_wrapped_and_native_sol_combine_in_the_same_direction() -> None:
    trades = classify_swap(
        event(
            token_inputs=(leg(WRAPPED_SOL_MINT, 300, decimals=9),),
            native_input_lamports=Decimal(200),
            token_outputs=(leg("B", 20),),
        )
    )
    assert trades[0].sol_amount_raw == Decimal(500)  # 300 wrapped + 200 native


# ── Multi-leg: one lump of SOL pays for several tokens ──────────────────────
def test_multi_leg_buy_splits_sol_proportionally_to_amount_received() -> None:
    trades = classify_swap(
        event(
            token_outputs=(leg("A", 300), leg("B", 700)),
            native_input_lamports=Decimal(1000),
        )
    )
    shares = {t.mint: t.sol_amount_raw for t in trades}
    assert shares == {"A": Decimal(300), "B": Decimal(700)}
    assert sum(shares.values()) == 1000  # every lamport accounted for


def test_multi_leg_sell_splits_sol_proportionally_to_amount_given_up() -> None:
    trades = classify_swap(
        event(
            token_inputs=(leg("A", 300), leg("B", 700)),
            native_output_lamports=Decimal(1000),
        )
    )
    assert all(t.side == SELL for t in trades)
    assert {t.mint: t.sol_amount_raw for t in trades} == {"A": Decimal(300), "B": Decimal(700)}


def test_uneven_split_gives_the_remainder_to_the_largest_leg() -> None:
    """10 lamports over legs weighted 1:2 floors to 3/6 = 9; the leftover 1
    must land on the larger (weight-2) leg, not be dropped."""
    trades = classify_swap(
        event(
            token_outputs=(leg("small", 1), leg("big", 2)),
            native_input_lamports=Decimal(10),
        )
    )
    shares = {t.mint: t.sol_amount_raw for t in trades}
    assert shares == {"small": Decimal(3), "big": Decimal(7)}
    assert sum(shares.values()) == 10


def test_a_tied_remainder_goes_to_the_first_leg() -> None:
    """Three equal-weight legs over 100: each floors to 33, leaving a
    remainder of 1 that must go to exactly one of them, deterministically."""
    trades = classify_swap(
        event(
            token_outputs=(leg("A", 10), leg("B", 10), leg("C", 10)),
            native_input_lamports=Decimal(100),
        )
    )
    shares = {t.mint: t.sol_amount_raw for t in trades}
    assert shares == {"A": Decimal(34), "B": Decimal(33), "C": Decimal(33)}
    assert sum(shares.values()) == 100


# ── Degenerate: every leg has zero weight ───────────────────────────────────
def test_zero_weight_legs_split_the_total_evenly_rather_than_dividing_by_zero() -> None:
    trades = classify_swap(
        event(
            token_outputs=(leg("A", 0), leg("B", 0)),
            native_input_lamports=Decimal(100),
        )
    )
    shares = {t.mint: t.sol_amount_raw for t in trades}
    assert shares == {"A": Decimal(50), "B": Decimal(50)}


# ── No legs at all ───────────────────────────────────────────────────────────
def test_an_event_with_no_legs_classifies_to_nothing() -> None:
    assert classify_swap(event()) == []
