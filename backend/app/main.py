"""Application entry point."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.db.session import check_database, dispose_engine
from app.errors import install_error_handlers
from app.logging import configure_logging, get_logger
from app.middleware import RequestContextMiddleware
from app.providers.registry import ProviderRegistry
from app.routers import meta as meta_router
from app.routers import tokens as tokens_router
from app.routers import wallets as wallets_router
from app.scheduler import build_scheduler, refresh_trending

logger = get_logger(__name__)

API_PREFIX = "/api/v1"

DESCRIPTION = """
Multi-provider Solana market and wallet analytics.

### Reading a response

Every endpoint returns the same envelope:

```json
{ "data": ..., "meta": { "source": "dexscreener", "fetched_at": "...", "cache_hit": false } }
```

`meta.source` is the provider that actually answered. **`snapshot` means the data
came from committed fixtures** — either demo mode is on, or every live provider for
that capability failed and the service degraded instead of erroring. Check
`meta.degraded_from` to see what was tried, and `GET /api/v1/meta/providers` for
per-provider circuit state.

### Running with zero API keys

With `DEMO_MODE=true` (the default) no credentials are needed and every endpoint
serves fixtures. With `DEMO_MODE=false` and no keys, DexScreener — which needs no
key — covers token overview and trending; wallet and candle endpoints fall back to
fixtures. Setting `BIRDEYE_API_KEY` adds real candles; `HELIUS_API_KEY` adds real
wallet data.

### Conventions

* **Amounts are JSON strings**, not numbers. Raw base-unit balances routinely
  exceed 2^53, and prices need more precision than a float carries. Parse them
  with a decimal library.
* **Raw amounts are authoritative.** `amount_raw` is an integer in the token's
  smallest unit; pair it with `decimals`. Scaled `amount` fields are conveniences.
* **All timestamps are UTC**, ISO 8601.
* **Pagination is keyset, never OFFSET.** Pass `page_info.next_cursor` back as
  `?cursor=` and treat it as opaque.
* **Errors are RFC 7807** `application/problem+json`, with the `request_id` that
  also appears in the server logs.
""".strip()

TAGS_METADATA = [
    {
        "name": "tokens",
        "description": "Token market data: trending, overview, candles, and recent trades.",
    },
    {
        "name": "wallets",
        "description": "Wallet portfolio and activity: holdings, trade history, derived stats.",
    },
    {
        "name": "meta",
        "description": (
            "Service introspection: aggregate stats, provider health and routing, "
            "liveness and readiness probes."
        ),
    },
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        registry = ProviderRegistry(settings)
        app.state.registry = registry
        app.state.settings = settings

        # Validate fixtures at boot. They are the fallback for everything, so a
        # malformed one should fail loudly now rather than during an outage.
        try:
            loaded = registry.preload_fixtures()
            logger.info("startup.fixtures_loaded", files=loaded)
        except Exception as exc:  # noqa: BLE001
            logger.error("startup.fixtures_invalid", error=str(exc))
            if not settings.demo_mode:
                raise

        db_ok, db_error = await check_database(settings)
        if db_ok:
            logger.info("startup.database_ready")
        else:
            # Not fatal: Postgres is a cache. Every read path degrades to calling
            # providers directly, so the API still works — just without persistence.
            logger.warning(
                "startup.database_unavailable",
                error=db_error,
                note="continuing without persistence; set DB_REQUIRED=true to fail fast",
            )
            if settings.db_required:
                raise RuntimeError(f"database is required but unavailable: {db_error}")

        logger.info(
            "startup.providers",
            demo_mode=settings.demo_mode,
            routing=registry.routing_table(),
        )

        scheduler = None
        if settings.scheduler_enabled:
            scheduler = build_scheduler(registry, settings)
            scheduler.start()
            app.state.scheduler = scheduler
            # Warm the cache immediately so the first request is not the one that
            # pays for the initial provider call.
            asyncio.create_task(refresh_trending(registry, settings))
            logger.info(
                "startup.scheduler_started",
                interval_seconds=settings.trending_refresh_seconds,
            )

        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            await registry.aclose()
            await dispose_engine()
            logger.info("shutdown.complete")

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=DESCRIPTION,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        # Nulls are meaningful in this API ("provider does not report this"), so
        # they stay in the payload rather than being stripped.
        openapi_extra=None,
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Server-Timing"],
    )

    install_error_handlers(app)

    app.include_router(tokens_router.router, prefix=API_PREFIX)
    app.include_router(wallets_router.router, prefix=API_PREFIX)
    app.include_router(meta_router.router, prefix=API_PREFIX)
    # Probes also live at the root, where orchestrators conventionally look.
    # Hidden from the schema so they do not appear twice in /docs.
    app.include_router(meta_router.router, include_in_schema=False)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "name": settings.app_name,
            "docs": "/docs",
            "openapi": "/openapi.json",
            "providers": f"{API_PREFIX}/meta/providers",
        }

    return app


app = create_app()
