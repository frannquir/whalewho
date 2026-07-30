"""Solana address and signature validation.

The real invariant is a 32-byte decode, not the character set alone — a string
can be valid base58 of a plausible length and still not be a pubkey. Each check
in :func:`validate_solana_address` (length, alphabet, byte count) is therefore
exercised on its own, not just the happy path.
"""

from __future__ import annotations

import pytest

from app.domain.validators import (
    InvalidAddressError,
    b58decode,
    is_valid_signature,
    is_valid_solana_address,
    validate_solana_address,
)

VALID_ADDRESSES = [
    "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",  # BONK, 44 chars
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC, 44 chars
    "So11111111111111111111111111111111111111112",  # wrapped SOL, 43 chars
    "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY",  # a wallet, 44 chars
]

# 33 base58 chars — a plausible address length — that decode to 24 bytes, not 32.
ADDRESS_SHAPED_BUT_24_BYTES = "QLbz7JHiBTspS962RLKV8GndWFwiEaqKL"

VALID_SIGNATURE = (
    "4jzQxVTaJ4Fe4Fct9y1aaT9hmVyEjpCqE2bL8JMnuLZbzHZwaL4kZZvNEZ6bEj6fGmiAdCPjmNQHCf8v994PAgDf"
)


# ── Valid addresses ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("address", VALID_ADDRESSES)
def test_validate_accepts_real_addresses(address: str) -> None:
    assert validate_solana_address(address) == address
    assert is_valid_solana_address(address) is True
    assert len(b58decode(address)) == 32


# ── Length window ───────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "address",
    [
        pytest.param("", id="empty"),
        pytest.param("abc", id="way-too-short"),
        pytest.param("1" * 31, id="one-under-minimum"),
        pytest.param("1" * 45, id="one-over-maximum"),
    ],
)
def test_validate_rejects_wrong_length(address: str) -> None:
    with pytest.raises(InvalidAddressError, match="32-44 characters"):
        validate_solana_address(address)
    assert is_valid_solana_address(address) is False


# ── Base58-excluded characters ──────────────────────────────────────────────
@pytest.mark.parametrize("excluded_char", ["0", "O", "I", "l"])
def test_validate_rejects_characters_outside_the_base58_alphabet(excluded_char: str) -> None:
    """0/O/I/l are excluded from base58 specifically to avoid visual confusion
    with 1/o/i — a real address can never legitimately contain one."""
    poisoned = excluded_char + VALID_ADDRESSES[0][1:]
    with pytest.raises(InvalidAddressError, match="invalid base58 character"):
        validate_solana_address(poisoned)


# ── Address-shaped but wrong byte count ─────────────────────────────────────
def test_validate_rejects_a_correctly_shaped_string_that_is_not_32_bytes() -> None:
    """Right length, right alphabet, wrong payload: the length check alone
    would let this through, so the 32-byte decode check has to be real."""
    with pytest.raises(InvalidAddressError, match=r"decode to 32 bytes, got 24"):
        validate_solana_address(ADDRESS_SHAPED_BUT_24_BYTES)


def test_validate_rejects_non_string_input() -> None:
    with pytest.raises(InvalidAddressError, match="must be a string"):
        validate_solana_address(12345)  # type: ignore[arg-type]


# ── b58decode directly ──────────────────────────────────────────────────────
def test_b58decode_preserves_leading_zero_bytes() -> None:
    """Each leading '1' encodes one leading zero byte, not nothing."""
    assert b58decode("1" * 5) == b"\x00" * 5


def test_b58decode_rejects_empty_and_invalid_characters() -> None:
    with pytest.raises(ValueError, match="empty base58"):
        b58decode("")
    with pytest.raises(ValueError, match="invalid base58 character"):
        b58decode("not0valid")


# ── Cursor signatures ────────────────────────────────────────────────────────
def test_is_valid_signature_accepts_a_real_signature() -> None:
    assert is_valid_signature(VALID_SIGNATURE) is True


@pytest.mark.parametrize(
    "signature",
    [
        pytest.param("tooshort", id="under-64-chars"),
        pytest.param("a" * 91, id="over-90-chars"),
        pytest.param(VALID_SIGNATURE[:-1] + "0", id="excluded-character"),
        pytest.param(None, id="not-a-string"),
    ],
)
def test_is_valid_signature_rejects_the_rest(signature: str | None) -> None:
    assert is_valid_signature(signature) is False  # type: ignore[arg-type]
