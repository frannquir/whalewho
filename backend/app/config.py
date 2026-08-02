"""Application settings.

Everything here has a working default so that a fresh clone with no ``.env``
boots straight into demo mode. Nothing in this file may raise on import.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProviderLimits(BaseSettings):
    """Per-provider resilience knobs.

    Defaults are deliberately below each provider's published ceiling; a
    portfolio demo has no reason to ride the limit.
    """

    requests_per_second: float = 2.0
    burst: int = 4
    timeout_seconds: float = 8.0
    max_connections: int = 10
    cache_ttl_seconds: int = 30
    max_attempts: int = 3
    circuit_failure_threshold: int = 5
    circuit_reset_seconds: float = 60.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    # ── Core ────────────────────────────────────────────────────────────────
    app_name: str = "Solana Analytics API"
    environment: str = "local"
    log_level: str = "INFO"
    log_json: bool = False

    demo_mode: bool = Field(
        default=True,
        description=(
            "When true, providers requiring credentials are never called and every "
            "capability resolves straight to the committed fixtures."
        ),
    )

    # ── Database ────────────────────────────────────────────────────────────
    # Postgres is a *cache* here, not a system of record. If it is unreachable
    # the API still serves live/fixture data — see app/db/session.py.
    database_url: str = "postgresql+asyncpg://solana:solana@localhost:5432/solana_analytics"
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_echo: bool = False
    db_required: bool = False
    # How long a single connect attempt may take. asyncpg defaults to 60s;
    # this is a cache, so waiting that long is never the right trade. This also
    # caps what the breaker's half-open probe costs, since that probe is paid by
    # whichever user request happens to trip it.
    db_connect_timeout_seconds: float = 2.0
    # How long the database circuit stays open after a failure. Re-attempting a
    # dead Postgres costs seconds per request (dual-stack resolution plus
    # pool_pre_ping), so the breaker is what keeps a DB outage cheap rather
    # than merely survivable. See app/db/session.py.
    #
    # With these defaults a sustained outage costs one request up to 2s per
    # minute, and every other request nothing; shortening the reset window
    # buys faster recovery detection at the price of more of those stalls.
    db_circuit_reset_seconds: float = 60.0

    # ── Credentials (all optional) ──────────────────────────────────────────
    helius_api_key: str | None = None
    birdeye_api_key: str | None = None

    # ── Provider endpoints ──────────────────────────────────────────────────
    helius_base_url: str = "https://mainnet.helius-rpc.com"
    birdeye_base_url: str = "https://public-api.birdeye.so"
    dexscreener_base_url: str = "https://api.dexscreener.com"

    # ── Per-provider limits ─────────────────────────────────────────────────
    # DexScreener publishes 300 req/min on the token endpoints and 60 req/min on
    # the boosts/profiles endpoints; 4 req/s with a burst of 8 stays clear of both.
    dexscreener_limits: ProviderLimits = ProviderLimits(
        requests_per_second=4.0, burst=8, cache_ttl_seconds=30
    )
    # Birdeye's free tier is ~1 req/s.
    birdeye_limits: ProviderLimits = ProviderLimits(
        requests_per_second=1.0, burst=2, cache_ttl_seconds=60
    )
    # Helius free tier is 2 req/s on the Enhanced Transactions API.
    helius_limits: ProviderLimits = ProviderLimits(
        requests_per_second=2.0, burst=4, cache_ttl_seconds=45
    )

    # ── Freshness: how long a Postgres row is considered good enough ─────────
    token_ttl_seconds: int = 60
    trending_ttl_seconds: int = 300
    candles_ttl_seconds: int = 300
    holdings_ttl_seconds: int = 120
    trades_ttl_seconds: int = 120

    # ── Provider preference order, highest priority first ───────────────────
    # A capability name maps to provider names; the registry walks the list and
    # falls through to the fixtures when every entry is exhausted.
    provider_order: dict[str, list[str]] = {
        "get_token_overview": ["birdeye", "dexscreener"],
        "get_token_ohlcv": ["birdeye"],
        "get_trending_tokens": ["birdeye", "dexscreener"],
        "get_wallet_holdings": ["helius"],
        "get_wallet_trades": ["helius"],
    }

    # ── Scheduler ───────────────────────────────────────────────────────────
    scheduler_enabled: bool = True
    trending_refresh_seconds: int = 300
    trending_refresh_limit: int = 20

    # ── HTTP ────────────────────────────────────────────────────────────────
    cors_origins: list[str] = ["*"]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Allow ``CORS_ORIGINS=a,b`` as well as a JSON list."""
        if isinstance(value, str) and not value.strip().startswith("["):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    def limits_for(self, provider_name: str) -> ProviderLimits:
        return {
            "dexscreener": self.dexscreener_limits,
            "birdeye": self.birdeye_limits,
            "helius": self.helius_limits,
        }.get(provider_name, ProviderLimits())


@lru_cache
def get_settings() -> Settings:
    return Settings()
