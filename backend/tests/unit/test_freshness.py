"""The read-path freshness rule: is a cached row young enough to skip a provider call.

The boundary is deliberately strict (``>``, not ``>=``): a row that ages out at
exactly ``ttl_seconds`` must already read as stale, not fresh for one more tick.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.freshness import age_seconds, is_fresh

NOW = datetime(2026, 7, 15, 12, 0, 0, tzinfo=UTC)
TTL = 60


# ── is_fresh ────────────────────────────────────────────────────────────────
def test_fresh_inside_the_ttl() -> None:
    assert is_fresh(NOW - timedelta(seconds=TTL - 1), TTL, now=NOW) is True


def test_stale_outside_the_ttl() -> None:
    assert is_fresh(NOW - timedelta(seconds=TTL + 1), TTL, now=NOW) is False


def test_exactly_at_the_ttl_boundary_is_stale() -> None:
    """`fetched_at + ttl == now` must not count as fresh — it is the instant
    the row expires, not the last instant it is good."""
    assert is_fresh(NOW - timedelta(seconds=TTL), TTL, now=NOW) is False


def test_one_second_before_the_boundary_is_fresh() -> None:
    assert is_fresh(NOW - timedelta(seconds=TTL) + timedelta(seconds=1), TTL, now=NOW) is True


def test_never_fetched_is_always_stale() -> None:
    assert is_fresh(None, TTL, now=NOW) is False


@pytest.mark.parametrize("ttl_seconds", [0, -1, -100])
def test_a_non_positive_ttl_is_always_stale(ttl_seconds: int) -> None:
    """A TTL of zero means "never cache", not "infinitely fresh"."""
    assert is_fresh(NOW, ttl_seconds, now=NOW) is False


def test_a_fetched_at_in_the_future_counts_as_fresh() -> None:
    """Clock skew between the app and Postgres should not trigger a stampede
    of provider calls; a future timestamp is treated as fresh, not an error."""
    assert is_fresh(NOW + timedelta(seconds=5), TTL, now=NOW) is True


def test_a_naive_fetched_at_is_assumed_to_share_now_s_timezone() -> None:
    naive = (NOW - timedelta(seconds=TTL - 1)).replace(tzinfo=None)
    assert is_fresh(naive, TTL, now=NOW) is True


# ── age_seconds ─────────────────────────────────────────────────────────────
def test_age_seconds_measures_the_gap() -> None:
    assert age_seconds(NOW - timedelta(seconds=90), now=NOW) == 90.0


def test_age_seconds_is_none_when_never_fetched() -> None:
    assert age_seconds(None, now=NOW) is None


def test_age_seconds_clamps_a_future_timestamp_to_zero() -> None:
    """Age cannot be negative even when `fetched_at` is ahead of `now`."""
    assert age_seconds(NOW + timedelta(seconds=30), now=NOW) == 0.0


def test_age_seconds_treats_a_naive_timestamp_as_now_s_timezone() -> None:
    naive = (NOW - timedelta(seconds=45)).replace(tzinfo=None)
    assert age_seconds(naive, now=NOW) == 45.0
