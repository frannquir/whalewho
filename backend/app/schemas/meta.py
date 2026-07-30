"""Models for the observability and landing-page endpoints."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Amount, OptAmount
from app.schemas.tokens import TokenSummary


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class ProviderCapability(BaseModel):
    name: str = Field(description="Capability method name, e.g. `get_token_overview`.")
    supported: bool = Field(description="Whether this provider implements it at all.")
    priority: int | None = Field(
        default=None,
        description="1-based position in the fallthrough order; `null` if not in the chain.",
    )


class ProviderStatus(BaseModel):
    """Everything the UI panel needs to explain the current data path."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "dexscreener",
                    "enabled": True,
                    "requires_api_key": False,
                    "has_credentials": True,
                    "circuit_state": "closed",
                    "consecutive_failures": 0,
                    "opens_at": None,
                    "calls_made": 128,
                    "calls_succeeded": 126,
                    "calls_failed": 2,
                    "cache_hits": 41,
                    "rate_limit_waits": 3,
                    "last_error": None,
                    "last_error_at": None,
                    "last_success_at": "2026-07-29T12:00:04Z",
                    "last_latency_ms": 143.2,
                    "avg_latency_ms": 168.4,
                    "requests_per_second": 4.0,
                    "capabilities": [
                        {"name": "get_token_overview", "supported": True, "priority": 2}
                    ],
                }
            ]
        }
    )

    name: str = Field(description="Provider identifier as used in `meta.source`.")
    enabled: bool = Field(
        description=(
            "False when the provider is switched off for this process — demo mode is "
            "on, or its API key is absent."
        )
    )
    requires_api_key: bool = Field(description="Whether this provider needs a credential.")
    has_credentials: bool = Field(description="Whether a credential is actually configured.")
    disabled_reason: str | None = Field(
        default=None, description="Why it is disabled, when it is."
    )

    circuit_state: CircuitState = Field(
        description=(
            "`closed` = in use. `open` = tripped, being skipped. `half_open` = the "
            "cooldown has elapsed and the next call is a probe."
        )
    )
    consecutive_failures: int = Field(description="Failures since the last success.")
    opens_at: datetime | None = Field(
        default=None, description="When an open circuit will next admit a probe."
    )

    calls_made: int = Field(description="Upstream HTTP calls attempted this process.")
    calls_succeeded: int = Field(description="How many returned usable data.")
    calls_failed: int = Field(description="How many failed after exhausting retries.")
    cache_hits: int = Field(description="Calls served from the in-process TTL cache instead.")
    rate_limit_waits: int = Field(description="Times a call waited on the local token bucket.")
    circuit_rejections: int = Field(
        default=0, description="Calls skipped outright because the circuit was open."
    )

    last_error: str | None = Field(default=None, description="Most recent failure message.")
    last_error_at: datetime | None = Field(default=None, description="When that failure happened.")
    last_success_at: datetime | None = Field(default=None, description="Last successful call.")
    last_latency_ms: float | None = Field(default=None, description="Latency of the last call.")
    avg_latency_ms: float | None = Field(
        default=None, description="Mean latency over successful calls this process."
    )

    requests_per_second: float = Field(description="Configured local rate limit.")
    capabilities: list[ProviderCapability] = Field(
        description="Per-capability support and position in the fallthrough chain."
    )


class ProvidersPanel(BaseModel):
    """Provider status plus the resolved routing table."""

    demo_mode: bool = Field(description="Whether the app is running in fixture-only demo mode.")
    providers: list[ProviderStatus] = Field(description="One entry per known provider.")
    routing: dict[str, list[str]] = Field(
        description=(
            "Capability -> ordered provider names actually attempted, ending in "
            "`snapshot`. This is the live chain, with disabled providers removed."
        ),
        examples=[{"get_token_overview": ["dexscreener", "snapshot"]}],
    )


class StatsOverview(BaseModel):
    """Landing-page headline numbers."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "tracked_tokens": 24,
                    "tracked_wallets": 3,
                    "trades_indexed": 180,
                    "total_market_cap_usd": "1284000000.00",
                    "total_volume_24h_usd": "44210993.00",
                    "avg_price_change_24h": "-1.8400",
                    "top_gainer": None,
                    "top_loser": None,
                    "trending_sample_size": 20,
                    "generated_at": "2026-07-29T12:00:00Z",
                }
            ]
        }
    )

    tracked_tokens: int = Field(description="Distinct tokens cached in Postgres.")
    tracked_wallets: int = Field(description="Distinct wallets ever requested.")
    trades_indexed: int = Field(description="Trade rows stored.")
    total_market_cap_usd: OptAmount = Field(
        default=None, description="Summed market cap across the trending sample."
    )
    total_volume_24h_usd: OptAmount = Field(
        default=None, description="Summed 24h volume across the trending sample."
    )
    avg_price_change_24h: OptAmount = Field(
        default=None, description="Mean 24h percent change across the trending sample."
    )
    top_gainer: TokenSummary | None = Field(
        default=None, description="Best 24h performer in the sample."
    )
    top_loser: TokenSummary | None = Field(
        default=None, description="Worst 24h performer in the sample."
    )
    trending_sample_size: int = Field(description="How many tokens the aggregates cover.")
    generated_at: datetime = Field(description="When these numbers were computed.")


class HealthStatus(BaseModel):
    status: str = Field(description="`ok` when the process is serving.", examples=["ok"])
    version: str = Field(description="Application version.", examples=["0.1.0"])
    demo_mode: bool = Field(description="Whether demo mode is active.")


class ReadinessComponent(BaseModel):
    name: str = Field(description="Component checked.")
    ready: bool = Field(description="Whether it is usable.")
    detail: str | None = Field(default=None, description="Extra context on failure.")


class ReadinessStatus(BaseModel):
    """Readiness is deliberately tolerant of a missing database.

    Postgres is a cache here: with it down we still serve provider and fixture
    data, so a DB outage must not take the service out of rotation. The same
    applies to a schema behind head — reported, but not fatal.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "status": "degraded",
                    "ready": True,
                    "components": [
                        {
                            "name": "database",
                            "ready": False,
                            "detail": "connection refused; serving without persistence",
                        },
                        {
                            "name": "migrations",
                            "ready": False,
                            "detail": "database unavailable; migration state unknown",
                        },
                        {"name": "providers", "ready": True, "detail": "1 of 3 enabled"},
                        {"name": "fixtures", "ready": True, "detail": "6 fixtures loaded"},
                    ],
                }
            ]
        }
    )

    status: str = Field(description="`ok`, `degraded`, or `unavailable`.")
    ready: bool = Field(description="Whether the process can serve requests.")
    components: list[ReadinessComponent] = Field(description="Per-dependency detail.")


class TokenStatsRow(BaseModel):
    """Used by /stats/overview aggregates."""

    tracked_tokens: int
    total_market_cap_usd: Amount
    total_volume_24h_usd: Amount
