"""The read-path freshness rule.

Read path is: check what Postgres already has -> if stale, call the registry ->
upsert -> return. That single decision is pure, so it lives here.
"""

from __future__ import annotations

from datetime import datetime, timedelta


def is_fresh(fetched_at: datetime | None, ttl_seconds: int, *, now: datetime) -> bool:
    """True when a stored row is young enough to serve without a provider call.

    ``None`` (never fetched) is always stale. A ``fetched_at`` in the future is
    treated as fresh rather than as an error: clock skew between the app and
    Postgres should not trigger a stampede of provider calls.
    """
    if fetched_at is None:
        return False
    if ttl_seconds <= 0:
        return False
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=now.tzinfo)
    return fetched_at + timedelta(seconds=ttl_seconds) > now


def age_seconds(fetched_at: datetime | None, *, now: datetime) -> float | None:
    if fetched_at is None:
        return None
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=now.tzinfo)
    return max((now - fetched_at).total_seconds(), 0.0)
