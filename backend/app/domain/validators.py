"""Solana address validation.

Pure: no network, no database, no framework imports. A self-contained base58
decoder keeps ``app/domain`` dependency-free and lets us assert the *real*
invariant (a Solana address decodes to exactly 32 bytes) rather than only
eyeballing the character set.
"""

from __future__ import annotations

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {char: index for index, char in enumerate(_B58_ALPHABET)}

MIN_ADDRESS_LEN = 32
MAX_ADDRESS_LEN = 44
PUBKEY_BYTES = 32

# 88 base58 chars is the canonical length of a 64-byte Solana signature.
MIN_SIGNATURE_LEN = 64
MAX_SIGNATURE_LEN = 90


class InvalidAddressError(ValueError):
    """Raised when a string is not a usable Solana address."""


def b58decode(value: str) -> bytes:
    """Decode base58 to bytes. Raises ``ValueError`` on any invalid character."""
    if not value:
        raise ValueError("empty base58 string")

    number = 0
    for char in value:
        digit = _B58_INDEX.get(char)
        if digit is None:
            raise ValueError(f"invalid base58 character: {char!r}")
        number = number * 58 + digit

    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    # Each leading '1' encodes one leading zero byte.
    leading_zeros = len(value) - len(value.lstrip("1"))
    return b"\x00" * leading_zeros + body


def is_valid_solana_address(value: str) -> bool:
    try:
        validate_solana_address(value)
    except InvalidAddressError:
        return False
    return True


def validate_solana_address(value: str) -> str:
    """Return ``value`` unchanged when it is a valid Solana address.

    Checks, in order: length window, base58 alphabet, and 32-byte decode.
    """
    if not isinstance(value, str):
        raise InvalidAddressError("address must be a string")

    if not (MIN_ADDRESS_LEN <= len(value) <= MAX_ADDRESS_LEN):
        raise InvalidAddressError(
            f"address must be {MIN_ADDRESS_LEN}-{MAX_ADDRESS_LEN} characters, got {len(value)}"
        )

    try:
        decoded = b58decode(value)
    except ValueError as exc:
        raise InvalidAddressError(str(exc)) from exc

    if len(decoded) != PUBKEY_BYTES:
        raise InvalidAddressError(
            f"address must decode to {PUBKEY_BYTES} bytes, got {len(decoded)}"
        )
    return value


def is_valid_signature(value: object) -> bool:
    """Loose check for a transaction signature (used when decoding cursors).

    Takes ``object`` rather than ``str`` because the only caller feeds it a
    component of a client-supplied cursor. Declaring ``str`` would make the
    isinstance check below dead code by definition — which is precisely the
    check that keeps a non-string from reaching ``len()`` as a ``TypeError``
    instead of a clean 422.
    """
    if not isinstance(value, str):
        return False
    if not (MIN_SIGNATURE_LEN <= len(value) <= MAX_SIGNATURE_LEN):
        return False
    return all(char in _B58_INDEX for char in value)
