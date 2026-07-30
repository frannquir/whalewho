"""Opaque keyset cursors.

``encode_cursor`` and ``decode_cursor`` must be exact inverses for anything this
codebase produces, and ``decode_cursor`` must reject anything it didn't — with
:class:`CursorError`, since that is what the router maps to a 422 rather than a
500 on a client-supplied string.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime

import pytest

from app.domain.cursor import CursorError, decode_cursor, encode_cursor

SIGNATURE = (
    "4jzQxVTaJ4Fe4Fct9y1aaT9hmVyEjpCqE2bL8JMnuLZbzHZwaL4kZZvNEZ6bEj6fGmiAdCPjmNQHCf8v994PAgDf"
)


def _raw(text: str) -> str:
    """Base64-encode arbitrary text, bypassing ``encode_cursor`` entirely.

    Lets a test hand ``decode_cursor`` an opaque string whose *shape* is wrong
    without going through the encoder that would never produce it.
    """
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# ── Round trip ──────────────────────────────────────────────────────────────
def test_round_trip_preserves_microseconds_and_signature() -> None:
    block_time = datetime(2026, 7, 29, 11, 32, 13, 123456, tzinfo=UTC)
    cursor = encode_cursor(block_time, SIGNATURE)
    assert decode_cursor(cursor) == (block_time, SIGNATURE)


def test_a_naive_block_time_is_encoded_as_utc() -> None:
    naive = datetime(2026, 7, 29, 11, 32, 13)
    aware = naive.replace(tzinfo=UTC)
    assert encode_cursor(naive, SIGNATURE) == encode_cursor(aware, SIGNATURE)


def test_cursor_is_url_safe() -> None:
    cursor = encode_cursor(datetime(2026, 7, 29, tzinfo=UTC), SIGNATURE)
    assert all(char not in cursor for char in "+/=")


# ── Rejected shapes ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("cursor", "match"),
    [
        pytest.param("", "non-empty string", id="empty-string"),
        pytest.param(None, "non-empty string", id="none"),
        pytest.param("!!!not-base64!!!", "not valid base64", id="not-base64"),
        pytest.param(_raw("no separator here"), "missing its signature", id="no-separator"),
        pytest.param(_raw("12345|"), "missing its signature", id="empty-signature"),
        pytest.param(_raw("not-a-number|" + SIGNATURE), "not an integer", id="non-integer-head"),
        pytest.param(_raw("99999999999999999999|" + SIGNATURE), "out of range", id="overflow"),
        pytest.param(_raw("12345|too-short"), "not valid base58", id="signature-too-short"),
        pytest.param(
            _raw("12345|" + "0" * 64), "not valid base58", id="signature-has-excluded-char"
        ),
    ],
)
def test_decode_rejects_malformed_input(cursor: str | None, match: str) -> None:
    with pytest.raises(CursorError, match=match):
        decode_cursor(cursor)  # type: ignore[arg-type]


def test_decode_rejects_truncated_base64() -> None:
    """A cursor missing its tail decodes to different bytes or fails outright,
    either way as a client error, never a decode traceback."""
    full = encode_cursor(datetime(2026, 7, 29, tzinfo=UTC), SIGNATURE)
    with pytest.raises(CursorError):
        decode_cursor(full[: len(full) // 2])


def test_cursor_error_is_a_value_error() -> None:
    """The router's ``ValueError`` handler must catch this without a special case."""
    assert issubclass(CursorError, ValueError)
