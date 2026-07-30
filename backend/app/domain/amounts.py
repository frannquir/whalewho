"""Decimal math over raw base units.

Hard rule for this codebase: token amounts are integers in the token's smallest
unit ("raw"), carried alongside ``decimals``. We never store a pre-divided
amount and we never let a binary float touch a balance — ``0.1 + 0.2`` problems
turn into silently wrong portfolio totals.

Conversion to a human-scaled number happens exactly once, at the edge, and
always through this module.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation

SOL_DECIMALS = 8
USD_QUANTUM = Decimal("0.01")
PRICE_QUANTUM = Decimal("0.00000001")  # NUMERIC(20,8) in Postgres
LAMPORTS_PER_SOL = Decimal(10) ** 9

# Native SOL is represented on-chain as wrapped SOL in swap routes; both refer to
# the same economic asset and we fold them together.
WRAPPED_SOL_MINT = "So11111111111111111111111111111111111111112"
NATIVE_SOL_MINT = "So11111111111111111111111111111111111111111"
SOL_MINTS = frozenset({WRAPPED_SOL_MINT, NATIVE_SOL_MINT})


def is_sol_mint(mint: str | None) -> bool:
    return mint in SOL_MINTS


def to_decimal(value: object, default: Decimal | None = None) -> Decimal | None:
    """Best-effort coercion of upstream JSON into ``Decimal``.

    Providers are inconsistent: prices arrive as strings, floats, ints, or null.
    Floats are routed through ``str`` so we take the shortest repr rather than
    the full binary expansion of the float.
    """
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, Decimal):
        return value
    try:
        if isinstance(value, float):
            return Decimal(str(value))
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return default
            return Decimal(text)
    except (InvalidOperation, ValueError):
        return default
    return default


def to_raw_int(value: object, default: int | None = None) -> int | None:
    """Coerce to an integer count of base units, truncating any fraction.

    Some providers report a raw balance as ``1.0e9``; truncation is correct
    because a fractional base unit cannot exist.
    """
    decimal_value = to_decimal(value)
    if decimal_value is None:
        return default
    try:
        return int(decimal_value.to_integral_value(rounding=ROUND_DOWN))
    except (InvalidOperation, OverflowError, ValueError):
        return default


def raw_to_ui(raw: object, decimals: int) -> Decimal:
    """Scale a raw base-unit amount into human units.

    ``raw_to_ui(1_500_000_000, 9) -> Decimal('1.5')``
    """
    amount = to_decimal(raw, Decimal(0)) or Decimal(0)
    if decimals <= 0:
        return amount
    return amount / (Decimal(10) ** decimals)


def ui_to_raw(amount: object, decimals: int) -> int:
    """Inverse of :func:`raw_to_ui`, truncating sub-base-unit dust."""
    value = to_decimal(amount, Decimal(0)) or Decimal(0)
    scaled = value * (Decimal(10) ** max(decimals, 0))
    return int(scaled.to_integral_value(rounding=ROUND_DOWN))


def lamports_to_sol(lamports: object) -> Decimal:
    return raw_to_ui(lamports, 9)


def usd_value(raw: object, decimals: int, price_usd: object) -> Decimal | None:
    """USD value of a raw balance at ``price_usd`` per whole token."""
    price = to_decimal(price_usd)
    if price is None:
        return None
    return quantize_usd(raw_to_ui(raw, decimals) * price)


def quantize_usd(value: object) -> Decimal | None:
    """Round to cents for NUMERIC(20,2) columns."""
    decimal_value = to_decimal(value)
    if decimal_value is None:
        return None
    return decimal_value.quantize(USD_QUANTUM, rounding=ROUND_HALF_UP)


def quantize_price(value: object) -> Decimal | None:
    """Round to 8dp for NUMERIC(20,8) columns."""
    decimal_value = to_decimal(value)
    if decimal_value is None:
        return None
    return decimal_value.quantize(PRICE_QUANTUM, rounding=ROUND_HALF_UP)


def safe_ratio(numerator: int, denominator: int) -> Decimal | None:
    """Ratio as a 4dp Decimal, or ``None`` when the denominator is zero.

    ``None`` is deliberate: a wallet with 7 buys and 0 sells has an *undefined*
    ratio, and coercing that to 7.0 or infinity would misreport it downstream.
    """
    if denominator == 0:
        return None
    return (Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.0001"))
