"""The freshness contract, defined once.

Every endpoint returns ``Envelope[T]``. Callers can therefore always answer two
questions without special-casing per route: where did this come from, and how
old is it? That is the whole point of the ``meta`` block — a demo that silently
serves fixtures is indistinguishable from a broken one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
)

from app.domain.validators import InvalidAddressError, validate_solana_address


class Source(StrEnum):
    """Where the payload actually came from."""

    BIRDEYE = "birdeye"
    HELIUS = "helius"
    DEXSCREENER = "dexscreener"
    SNAPSHOT = "snapshot"


def _validate_address(value: object) -> object:
    """Raise a plain ``ValueError`` so FastAPI renders it as a 422."""
    if isinstance(value, str):
        try:
            return validate_solana_address(value)
        except InvalidAddressError as exc:
            raise ValueError(str(exc)) from exc
    return value


SolanaAddress = Annotated[
    str,
    BeforeValidator(_validate_address),
    WithJsonSchema(
        {
            "type": "string",
            "title": "Solana address",
            "description": (
                "Base58-encoded Solana public key: 32-44 characters that decode to "
                "exactly 32 bytes."
            ),
            "minLength": 32,
            "maxLength": 44,
            "pattern": "^[1-9A-HJ-NP-Za-km-z]{32,44}$",
            "examples": ["DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"],
        }
    ),
]

# Numeric values are Decimal end to end (never float). They serialize as JSON
# *strings* for two reasons: a raw base-unit amount can exceed 2^53 and would
# lose precision as a JS number, and a price like 0.000002904 must not come back
# as 2.904e-06. The frontend parses these with a decimal library.
Amount = Annotated[
    Decimal,
    PlainSerializer(str, return_type=str),
    WithJsonSchema({"type": "string", "format": "decimal", "examples": ["0.000002904"]}),
]
OptAmount = Amount | None


class Meta(BaseModel):
    """Provenance for one response."""

    model_config = ConfigDict(use_enum_values=True)

    source: Source = Field(
        description=(
            "Which provider served this payload. `snapshot` means it came from the "
            "committed fixtures — either demo mode is on, or every live provider "
            "for this capability failed and we degraded rather than erroring."
        ),
        examples=["dexscreener"],
    )
    fetched_at: datetime = Field(
        description="UTC instant the underlying data was retrieved from `source`.",
        examples=["2026-07-29T12:00:00Z"],
    )
    cache_hit: bool = Field(
        description=(
            "True when served without a live upstream call this request — from the "
            "in-process TTL cache or a still-fresh Postgres row."
        ),
        examples=[False],
    )
    stale: bool = Field(
        default=False,
        description=(
            "True when `source` is a degraded fallback rather than the preferred "
            "provider for this capability. Render a 'showing snapshot data' hint."
        ),
        examples=[False],
    )
    snapshot_captured_at: datetime | None = Field(
        default=None,
        description=(
            "Only set when `source` is `snapshot`: when the fixture was originally "
            "captured from a live provider. `fetched_at` is when this process read "
            "it off disk, so the two together show both freshness and real age."
        ),
        examples=[None],
    )
    degraded_from: list[str] | None = Field(
        default=None,
        description=(
            "Providers that were tried and failed before this one answered, in "
            "order. Non-null only after a fallthrough; useful for a status banner."
        ),
        examples=[None],
    )

    @classmethod
    def snapshot(
        cls,
        *,
        fetched_at: datetime | None = None,
        cache_hit: bool = False,
        captured_at: datetime | None = None,
        degraded_from: list[str] | None = None,
    ) -> Meta:
        return cls(
            source=Source.SNAPSHOT,
            fetched_at=fetched_at or datetime.now(UTC),
            cache_hit=cache_hit,
            stale=True,
            snapshot_captured_at=captured_at,
            degraded_from=degraded_from or None,
        )


class Envelope[T](BaseModel):
    """Uniform wrapper: ``{"data": ..., "meta": {...}}``."""

    data: T
    meta: Meta

    @classmethod
    def of(cls, data: T, meta: Meta) -> Envelope[T]:
        return cls(data=data, meta=meta)


class PageInfo(BaseModel):
    """Keyset pagination state. There is deliberately no total count — computing
    one would require the OFFSET-style scan this API avoids."""

    next_cursor: str | None = Field(
        default=None,
        description=(
            "Opaque cursor for the next page; `null` when the end has been reached. "
            "Pass it back verbatim as `?cursor=`."
        ),
        examples=["MTc1Mzc5MDQwMDAwMDAwMHw1Rm9v"],
    )
    has_more: bool = Field(
        default=False, description="Whether another page is available.", examples=[True]
    )
    limit: int = Field(description="Page size that was applied.", examples=[50])
