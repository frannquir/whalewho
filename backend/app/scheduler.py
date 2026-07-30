"""In-process background refresh of the trending list.

WHY IN-PROCESS IS ACCEPTABLE HERE
---------------------------------
APScheduler runs on the same event loop as the API. There is exactly one job, it
takes one HTTP call plus one batched upsert, and it runs every five minutes. At
that scale a separate worker plus a broker would be three more moving parts to
explain and deploy, for a job whose entire purpose is keeping one cached list warm.

The properties we knowingly give up:

* **At-most-once, per process.** Two replicas run the job twice. Harmless here —
  the write is an idempotent upsert, so a duplicate run costs one redundant
  provider call, not corrupt data.
* **No durability.** A restart mid-job just means the next tick does the work.
* **No backpressure isolation.** A pathologically slow provider call occupies the
  loop's scheduler slot; the job is capped with ``misfire_grace_time`` and
  ``max_instances=1`` so ticks cannot pile up.

WHAT WOULD REPLACE IT UNDER REAL LOAD
------------------------------------
Once there is more than one replica, or jobs that must not double-run, this moves
out: Celery (or arq/Dramatiq) with a Redis or SQS broker and beat for scheduling,
plus a distributed lock — or Postgres advisory locks if a broker is not warranted
— so exactly one worker owns each tick. Per-token candle backfill would go the
same way, since it fans out into hundreds of calls and needs real retry semantics.
The refresh function below is deliberately a plain coroutine taking a session, so
that migration is a change of caller, not a rewrite.
"""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import Settings
from app.db.session import get_sessionmaker
from app.logging import get_logger
from app.providers.registry import ProviderRegistry
from app.services.tokens import TokenService

logger = get_logger(__name__)

JOB_ID = "refresh-trending"


async def refresh_trending(registry: ProviderRegistry, settings: Settings) -> int:
    """Refresh the trending list and warm the token cache. Returns tokens written.

    Errors are logged and swallowed: an unhandled exception in an APScheduler job
    would kill the job, and a background refresh failing is not a reason to stop
    trying. The read path degrades on its own anyway.
    """
    factory = get_sessionmaker(settings)
    try:
        if factory is None:
            # No database, but the refresh still warms the provider TTL cache,
            # which is most of the benefit.
            service = TokenService(None, registry, settings)
            result = await service.get_trending(settings.trending_refresh_limit)
        else:
            async with factory() as session:
                service = TokenService(session, registry, settings)
                result = await service.get_trending(settings.trending_refresh_limit)

        logger.info(
            "scheduler.trending_refreshed",
            tokens=len(result.data),
            source=result.meta.source,
            cache_hit=result.meta.cache_hit,
            persisted=factory is not None,
        )
        return len(result.data)
    except Exception as exc:  # noqa: BLE001 - a failed tick must not kill the job
        logger.warning("scheduler.trending_failed", error=f"{type(exc).__name__}: {exc}")
        return 0


def build_scheduler(registry: ProviderRegistry, settings: Settings) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        refresh_trending,
        trigger=IntervalTrigger(seconds=settings.trending_refresh_seconds),
        args=(registry, settings),
        id=JOB_ID,
        name="Refresh trending tokens",
        # Never let two ticks overlap; a slow provider would otherwise queue them.
        max_instances=1,
        coalesce=True,
        # If the loop was busy, run a late tick rather than skipping it — but give
        # up after a minute, by which point the next tick is nearly due.
        misfire_grace_time=60,
        # Run shortly after boot so the first request already has warm data,
        # rather than waiting a full interval.
        next_run_time=None,
    )
    return scheduler
