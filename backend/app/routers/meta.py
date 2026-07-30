"""Observability endpoints: provider status, landing-page stats, health probes."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.config import get_settings
from app.deps import RegistryDep, StatsServiceDep
from app.routers._docs import FRESHNESS_NOTE, UNAVAILABLE_RESPONSE
from app.schemas.common import Envelope
from app.schemas.meta import (
    HealthStatus,
    ProvidersPanel,
    ReadinessStatus,
    StatsOverview,
)

router = APIRouter(tags=["meta"])


@router.get(
    "/stats/overview",
    response_model=Envelope[StatsOverview],
    summary="Landing-page headline numbers",
    description=f"""
Aggregate numbers for a dashboard header.

Two different sources, deliberately:

* `tracked_tokens`, `tracked_wallets`, and `trades_indexed` describe **this
  deployment's** cache — how much data it has accumulated.
* `total_market_cap_usd`, `total_volume_24h_usd`, `avg_price_change_24h`,
  `top_gainer`, and `top_loser` are computed over the current trending sample, so
  the page shows real market numbers even against a completely cold database.
  `trending_sample_size` tells you how many tokens the aggregates cover.

`meta` describes the trending fetch that produced the market aggregates.

{FRESHNESS_NOTE}
""",
    responses={**UNAVAILABLE_RESPONSE},
)
async def get_overview(service: StatsServiceDep) -> Envelope[StatsOverview]:
    result = await service.get_overview()
    return result.to_envelope()


@router.get(
    "/meta/providers",
    response_model=ProvidersPanel,
    summary="Provider status and routing table",
    description="""
Live status for every configured provider, plus the resolved routing table. This
powers the status panel in the demo UI and is the fastest way to understand why a
given response came from where it did.

**`routing`** maps each capability to the ordered list of providers that will
actually be attempted, with disabled ones already removed. Every chain ends in
`snapshot`, which is why no endpoint can hard-fail on an upstream outage.

**Per provider:**

* `enabled` / `disabled_reason` — off because demo mode is on, or because its API
  key is absent. `has_credentials` distinguishes the two.
* `circuit_state` — `closed` (in use), `open` (tripped, being skipped), or
  `half_open` (cooldown elapsed, next call is a single probe). A circuit opens
  after 5 consecutive failures and stays open for 60s. `opens_at` is when an open
  circuit will next admit a probe.
* `calls_made` / `calls_succeeded` / `calls_failed` — HTTP attempts this process.
* `cache_hits` — calls served from the in-process TTL cache instead of the network.
* `rate_limit_waits` — times a call waited on the local token bucket.
* `circuit_rejections` — calls skipped outright because the circuit was open.
* `last_error` / `last_error_at` / `last_success_at` — most recent outcomes.
* `last_latency_ms` / `avg_latency_ms` — timing over successful calls.
* `capabilities` — what the adapter implements, and its position in each chain.

Counters are per-process and reset on restart: the limiter, breaker, and cache are
all in-memory, with no Redis. This response is not wrapped in an envelope — it
describes the service itself rather than upstream data, so it has no `meta.source`.
""",
)
async def get_providers(registry: RegistryDep) -> ProvidersPanel:
    return registry.status_panel()


@router.get(
    "/healthz",
    response_model=HealthStatus,
    summary="Liveness probe",
    description=(
        "Liveness only: returns 200 whenever the process is running and able to "
        "serve. It touches no dependency on purpose — a database blip must not "
        "cause an orchestrator to restart a process that is serving fine. Use "
        "`/readyz` for dependency detail."
    ),
)
async def healthz() -> HealthStatus:
    settings = get_settings()
    return HealthStatus(status="ok", version="0.1.0", demo_mode=settings.demo_mode)


@router.get(
    "/readyz",
    response_model=ReadinessStatus,
    summary="Readiness probe",
    description="""
Per-dependency readiness.

Deliberately tolerant: `status` is `degraded` (with HTTP **200**) when Postgres is
unreachable, because Postgres is a cache here — the service still answers from
providers and fixtures, so removing it from rotation would make an outage worse.

The `migrations` component reports whether the schema is at the latest Alembic
revision. It is separate from `database` because a reachable database can still be
one revision behind, which fails on the first query touching a new column — and
`detail` then names the revision gap instead of leaving a mystery. Being behind
head also only degrades, for the same reason a missing database does.

`status` is `unavailable` with HTTP **503** only when the fixtures cannot be read,
since that is the one dependency with no fallback behind it.
""",
    responses={
        503: {
            "model": ReadinessStatus,
            "description": "Fixtures are unreadable; the fallback path is broken.",
        }
    },
)
async def readyz(service: StatsServiceDep, response: Response) -> ReadinessStatus:
    readiness = await service.readiness()
    if not readiness.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return readiness
