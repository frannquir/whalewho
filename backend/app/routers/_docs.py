"""Shared OpenAPI response documentation.

The frontend generates its types from this schema, so error shapes are declared
as carefully as success shapes — an undocumented 422 becomes an `any` in the
generated client.
"""

from __future__ import annotations

from typing import Any

from app.errors import CONTENT_TYPE, ProblemDetail

_PROBLEM = {"model": ProblemDetail, "content": {CONTENT_TYPE: {}}}


def problem(description: str) -> dict[str, Any]:
    return {**_PROBLEM, "description": description}


VALIDATION_RESPONSE: dict[int | str, dict[str, Any]] = {
    422: problem(
        "The address, mint, cursor, or query parameter is malformed. Solana "
        "addresses must be base58 and decode to 32 bytes."
    )
}

NOT_FOUND_RESPONSE: dict[int | str, dict[str, Any]] = {
    404: problem("No provider has a record of this token.")
}

UNAVAILABLE_RESPONSE: dict[int | str, dict[str, Any]] = {
    503: problem(
        "Every provider failed *and* the fixture fallback could not be read. "
        "This indicates a deployment problem, not an upstream outage — normal "
        "provider failures degrade to `source: \"snapshot\"` with a 200."
    )
}

FRESHNESS_NOTE = """
**Freshness contract.** The payload is wrapped in `{ "data": ..., "meta": ... }`.
Check `meta.source` to see which provider answered: `snapshot` means the response
came from committed fixtures, because demo mode is on or every live provider for
this capability failed. `meta.cache_hit` is true when no upstream call was made
this request. `meta.degraded_from` lists providers that were tried and failed.
""".strip()
