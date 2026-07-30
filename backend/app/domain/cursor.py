"""Opaque keyset-pagination cursors.

A cursor encodes ``(block_time, signature)`` — the exact tuple the trades
indexes are sorted on. Keyset beats OFFSET here for two reasons: cost stays
constant as the offset grows, and rows arriving mid-pagination cannot shift a
page boundary and make a row appear twice or not at all.

The base64 wrapper is not security, it is a contract: clients must treat the
value as opaque and hand it straight back.
"""

from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime

from app.domain.validators import is_valid_signature

_SEPARATOR = "|"


class CursorError(ValueError):
    """Raised when a cursor is malformed, truncated, or not ours."""


def encode_cursor(block_time: datetime, signature: str) -> str:
    """Encode a sort position into a URL-safe opaque string."""
    if block_time.tzinfo is None:
        block_time = block_time.replace(tzinfo=UTC)
    micros = int(block_time.astimezone(UTC).timestamp() * 1_000_000)
    raw = f"{micros}{_SEPARATOR}{signature}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Decode a cursor back into ``(block_time, signature)``.

    Raises :class:`CursorError` on anything we did not produce, so the router
    can turn it into a 422 instead of leaking a decode traceback.
    """
    if not cursor or not isinstance(cursor, str):
        raise CursorError("cursor must be a non-empty string")

    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(cursor + padding).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise CursorError("cursor is not valid base64") from exc

    head, separator, signature = raw.partition(_SEPARATOR)
    if not separator or not signature:
        raise CursorError("cursor is missing its signature component")

    try:
        micros = int(head)
    except ValueError as exc:
        raise CursorError("cursor timestamp is not an integer") from exc

    try:
        block_time = datetime.fromtimestamp(micros / 1_000_000, tz=UTC)
    except (OSError, OverflowError, ValueError) as exc:
        raise CursorError("cursor timestamp is out of range") from exc

    if not is_valid_signature(signature):
        raise CursorError("cursor signature is not valid base58")

    return block_time, signature
