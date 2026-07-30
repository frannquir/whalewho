"""Decimal math over raw base units.

The invariant under test is the one the module docstring claims: a token amount
survives the trip from chain to JSON without ever being represented as a binary
float. Two things follow, and both are asserted here rather than assumed:

* Values above 2^53 round-trip exactly. That is the threshold where a float
  stops being able to count integers, and raw balances routinely exceed it.
* No result path ever produces a ``float``. A single ``float()`` anywhere in
  this module would be invisible in small examples and catastrophic in totals,
  so :func:`assert_no_float` checks the type, not just the value.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain.amounts import (
    LAMPORTS_PER_SOL,
    NATIVE_SOL_MINT,
    PRICE_QUANTUM,
    SOL_MINTS,
    USD_QUANTUM,
    WRAPPED_SOL_MINT,
    is_sol_mint,
    lamports_to_sol,
    quantize_price,
    quantize_usd,
    raw_to_ui,
    safe_ratio,
    to_decimal,
    to_raw_int,
    ui_to_raw,
    usd_value,
)

# 2^53 is where a float64 stops being able to represent consecutive integers.
FLOAT_INT_LIMIT = 2**53


def assert_no_float(value: object) -> None:
    """Fail if a float reached a result path, even one that compares equal."""
    assert not isinstance(value, float), f"float leaked into a result: {value!r}"


# ── to_decimal ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("not a number", None),
        ("1.5", Decimal("1.5")),
        ("  2.25  ", Decimal("2.25")),
        (3, Decimal(3)),
        (0, Decimal(0)),
        (-7, Decimal(-7)),
        (Decimal("9.99"), Decimal("9.99")),
        ("1e-9", Decimal("1E-9")),
        ("0.000002904", Decimal("0.000002904")),
    ],
)
def test_to_decimal_coerces_upstream_json(raw: object, expected: Decimal | None) -> None:
    result = to_decimal(raw)
    assert result == expected
    assert_no_float(result)


def test_to_decimal_routes_floats_through_str() -> None:
    """0.1 must become Decimal('0.1'), not the full binary expansion.

    ``Decimal(0.1)`` is 0.1000000000000000055511151231257827..., which is what a
    naive coercion would store and then surface as a wrong price.
    """
    assert to_decimal(0.1) == Decimal("0.1")
    assert to_decimal(0.1) != Decimal(0.1)


def test_to_decimal_rejects_bool() -> None:
    """``True`` is an ``int`` subclass; accepting it would store a price of 1."""
    assert to_decimal(True) is None
    assert to_decimal(False) is None


def test_to_decimal_honours_default() -> None:
    assert to_decimal(None, Decimal(5)) == Decimal(5)
    assert to_decimal("garbage", Decimal(5)) == Decimal(5)


# ── to_raw_int ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1000000000", 1_000_000_000),
        (1.0e9, 1_000_000_000),  # some providers report raw balances in E notation
        ("1.9", 1),  # a fractional base unit cannot exist -> truncate
        ("-1.9", -1),  # truncation is toward zero, not toward -inf
        (Decimal("123.999"), 123),
        (None, None),
        ("", None),
        ("junk", None),
    ],
)
def test_to_raw_int_truncates(raw: object, expected: int | None) -> None:
    assert to_raw_int(raw) == expected


def test_to_raw_int_preserves_values_beyond_float_range() -> None:
    huge = 18_446_744_073_709_551_615  # u64 max
    assert to_raw_int(str(huge)) == huge


# ── raw_to_ui ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "decimals", "expected"),
    [
        (1_500_000_000, 9, Decimal("1.5")),
        (1_000_000, 6, Decimal("1")),
        (1, 6, Decimal("0.000001")),
        (123_456, 0, Decimal("123456")),  # 0 decimals: the raw value is the value
        (0, 9, Decimal("0")),
        (0, 0, Decimal("0")),
        (None, 9, Decimal("0")),
        (1_500_000_000, -3, Decimal("1500000000")),  # negative decimals are a no-op
    ],
)
def test_raw_to_ui_scales(raw: object, decimals: int, expected: Decimal) -> None:
    result = raw_to_ui(raw, decimals)
    assert result == expected
    assert_no_float(result)


@pytest.mark.parametrize("decimals", [0, 6, 9])
def test_raw_to_ui_at_the_required_decimal_widths(decimals: int) -> None:
    """0, 6, and 9 are USDC-style, SPL-default, and SOL-style respectively."""
    raw = 7 * 10**decimals
    assert raw_to_ui(raw, decimals) == Decimal(7)


def test_raw_to_ui_beyond_float_precision() -> None:
    """A balance above 2^53 keeps every digit; a float would round it."""
    raw = FLOAT_INT_LIMIT + 1
    scaled = raw_to_ui(raw, 0)
    assert scaled == Decimal(FLOAT_INT_LIMIT + 1)
    # The point of the exercise: the float path loses exactly this value.
    assert float(FLOAT_INT_LIMIT + 1) == float(FLOAT_INT_LIMIT)
    assert scaled != Decimal(FLOAT_INT_LIMIT)


# ── ui_to_raw ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("amount", "decimals", "expected"),
    [
        (Decimal("1.5"), 9, 1_500_000_000),
        ("1", 6, 1_000_000),
        (Decimal("0.0000001"), 6, 0),  # sub-base-unit dust truncates to nothing
        (Decimal("1.9999999"), 6, 1_999_999),
        (Decimal("123456"), 0, 123_456),
        (None, 9, 0),
        (Decimal("1.5"), -2, 1),  # negative decimals clamp to 0
    ],
)
def test_ui_to_raw_truncates_dust(amount: object, decimals: int, expected: int) -> None:
    assert ui_to_raw(amount, decimals) == expected


@pytest.mark.parametrize("decimals", [0, 6, 9])
def test_raw_to_ui_and_ui_to_raw_are_inverse(decimals: int) -> None:
    raw = 123_456_789_012_345_678
    assert ui_to_raw(raw_to_ui(raw, decimals), decimals) == raw


# ── Property-based round trips ──────────────────────────────────────────────
@given(
    raw=st.integers(min_value=0, max_value=2**64 - 1),
    decimals=st.integers(min_value=0, max_value=18),
)
@settings(max_examples=400)
def test_round_trip_is_lossless_for_any_u64(raw: int, decimals: int) -> None:
    """raw -> scaled -> raw is the identity for every u64 at every valid width.

    Stated as a law rather than a handful of examples: this is the property the
    whole "store raw, scale at the edge" convention rests on, and the failure
    mode it guards against (precision loss) only appears at magnitudes an
    example-based test is unlikely to pick.
    """
    scaled = raw_to_ui(raw, decimals)
    assert_no_float(scaled)
    assert ui_to_raw(scaled, decimals) == raw


@given(
    raw=st.integers(min_value=FLOAT_INT_LIMIT, max_value=2**64 - 1),
    decimals=st.integers(min_value=0, max_value=18),
)
@settings(max_examples=200)
def test_round_trip_above_float_precision(raw: int, decimals: int) -> None:
    """The same law, restricted to magnitudes a float provably cannot hold."""
    assert ui_to_raw(raw_to_ui(raw, decimals), decimals) == raw


@given(value=st.decimals(allow_nan=False, allow_infinity=False, places=6))
def test_to_decimal_is_idempotent(value: Decimal) -> None:
    assert to_decimal(to_decimal(value)) == value


@given(raw=st.integers(min_value=0, max_value=2**64 - 1))
def test_lamports_to_sol_matches_explicit_division(raw: int) -> None:
    assert lamports_to_sol(raw) == Decimal(raw) / LAMPORTS_PER_SOL


# ── lamports_to_sol ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("lamports", "expected"),
    [
        (1_000_000_000, Decimal("1")),
        (4_821_730_000, Decimal("4.82173")),
        (1, Decimal("0.000000001")),
        (0, Decimal("0")),
        (None, Decimal("0")),
        ("2500000000", Decimal("2.5")),
    ],
)
def test_lamports_to_sol(lamports: object, expected: Decimal) -> None:
    result = lamports_to_sol(lamports)
    assert result == expected
    assert_no_float(result)


def test_lamports_to_sol_uses_nine_decimals() -> None:
    """SOL has 9 decimals; 1e9 lamports is exactly 1 SOL."""
    assert lamports_to_sol(LAMPORTS_PER_SOL) == Decimal(1)


# ── quantize_usd ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.005", Decimal("1.01")),  # HALF_UP, not banker's rounding
        ("1.004", Decimal("1.00")),
        ("2.675", Decimal("2.68")),
        ("1.015", Decimal("1.02")),
        ("0", Decimal("0.00")),
        ("-1.005", Decimal("-1.01")),  # HALF_UP is away from zero
        ("12500", Decimal("12500.00")),
        (None, None),
        ("", None),
        ("junk", None),
    ],
)
def test_quantize_usd_rounds_half_up(value: object, expected: Decimal | None) -> None:
    result = quantize_usd(value)
    assert result == expected
    assert_no_float(result)
    if result is not None:
        assert result.as_tuple().exponent == USD_QUANTUM.as_tuple().exponent


def test_quantize_usd_zero_is_two_decimal_places() -> None:
    """``Decimal('0.00')`` and ``Decimal('0')`` compare equal but serialise
    differently, and the API returns these as strings."""
    assert str(quantize_usd(0)) == "0.00"


# ── quantize_price ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.000002904", Decimal("0.00000290")),
        ("0.000002905", Decimal("0.00000291")),  # HALF_UP at the 8th place
        ("1", Decimal("1.00000000")),
        ("0.000000001", Decimal("0.00000000")),  # below 8dp resolution
        (None, None),
        ("junk", None),
    ],
)
def test_quantize_price_rounds_to_eight_places(
    value: object, expected: Decimal | None
) -> None:
    result = quantize_price(value)
    assert result == expected
    assert_no_float(result)
    if result is not None:
        assert result.as_tuple().exponent == PRICE_QUANTUM.as_tuple().exponent


# ── usd_value ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "decimals", "price", "expected"),
    [
        (12_500_000_000, 6, "1.00", Decimal("12500.00")),
        (1_500_000_000, 9, "150", Decimal("225.00")),
        (0, 9, "150", Decimal("0.00")),
        (1_000_000, 6, "0", Decimal("0.00")),
        (1_000_000, 6, None, None),  # unpriced, not zero
        (None, 6, "1.00", Decimal("0.00")),
    ],
)
def test_usd_value(
    raw: object, decimals: int, price: object, expected: Decimal | None
) -> None:
    result = usd_value(raw, decimals, price)
    assert result == expected
    assert_no_float(result)


def test_usd_value_is_none_not_zero_when_unpriced() -> None:
    """None means "we could not price this"; 0 would claim it is worthless."""
    assert usd_value(10**18, 9, None) is None


def test_usd_value_survives_a_whale_balance() -> None:
    """A balance well past 2^53 priced at a real number stays exact."""
    raw = 900_000_000_000 * 10**9
    assert usd_value(raw, 9, "2.50") == Decimal("2250000000000.00")


# ── safe_ratio ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [
        (25, 17, Decimal("1.4706")),
        (1, 1, Decimal("1.0000")),
        (0, 5, Decimal("0.0000")),
        (7, 0, None),  # undefined, not infinity
        (0, 0, None),
        (1, 3, Decimal("0.3333")),
    ],
)
def test_safe_ratio(numerator: int, denominator: int, expected: Decimal | None) -> None:
    result = safe_ratio(numerator, denominator)
    assert result == expected
    assert_no_float(result)


@given(
    numerator=st.integers(min_value=0, max_value=10_000),
    denominator=st.integers(min_value=1, max_value=10_000),
)
def test_safe_ratio_is_never_a_float(numerator: int, denominator: int) -> None:
    result = safe_ratio(numerator, denominator)
    assert isinstance(result, Decimal)
    assert result.as_tuple().exponent == -4


# ── SOL mint identity ───────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("mint", "expected"),
    [
        (WRAPPED_SOL_MINT, True),
        (NATIVE_SOL_MINT, True),
        ("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", False),
        ("", False),
        (None, False),
    ],
)
def test_is_sol_mint(mint: str | None, expected: bool) -> None:
    assert is_sol_mint(mint) is expected


def test_wrapped_and_native_sol_differ_by_one_character() -> None:
    """Both are folded together, so a typo swapping them must not go unnoticed."""
    assert WRAPPED_SOL_MINT != NATIVE_SOL_MINT
    assert WRAPPED_SOL_MINT.endswith("2")
    assert NATIVE_SOL_MINT.endswith("1")
    assert SOL_MINTS == frozenset({WRAPPED_SOL_MINT, NATIVE_SOL_MINT})


# ── No float anywhere in the module's result paths ──────────────────────────
@given(
    raw=st.integers(min_value=0, max_value=2**64 - 1),
    decimals=st.integers(min_value=0, max_value=18),
    price=st.decimals(
        min_value=Decimal("0.00000001"),
        max_value=Decimal("1000000"),
        allow_nan=False,
        allow_infinity=False,
        places=8,
    ),
)
@settings(max_examples=200)
def test_no_result_path_ever_returns_a_float(
    raw: int, decimals: int, price: Decimal
) -> None:
    assume(price > 0)
    for result in (
        to_decimal(raw),
        raw_to_ui(raw, decimals),
        lamports_to_sol(raw),
        quantize_usd(price),
        quantize_price(price),
        usd_value(raw, decimals, price),
    ):
        assert_no_float(result)
        assert result is None or isinstance(result, Decimal)
