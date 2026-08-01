"""Per-provider resilience: rate limiting, retries, circuit breaking, caching.

WHY EVERYTHING HERE IS IN-PROCESS
---------------------------------
The token bucket, circuit breaker, and TTL cache are plain objects in this
process's memory. There is no Redis and no shared coordination, which means the
guarantees are per-worker: run four uvicorn workers and you get four buckets,
so the effective upstream rate is 4x what a single bucket allows.

That is a deliberate trade for this project, on three grounds:

* This is a single-process portfolio demo. One worker means the per-process
  limit *is* the global limit, and the numbers are configured well under each
  provider's published ceiling, so even a few workers stay safe.
* Correctness does not depend on it. The limiter and breaker are politeness and
  fail-fast mechanisms; the registry's fallthrough-to-fixture path is what
  actually keeps responses flowing when a provider misbehaves.
* It removes an entire service from the deployment. A reviewer can clone and run
  this with Postgres alone.

What would replace it under real load: move the bucket and breaker state into
Redis (or a sidecar proxy such as Envoy with a global rate-limit service) so all
workers share one budget, and swap the TTL cache for Redis with a stampede lock
so N concurrent misses collapse into one upstream call. The seams are already
here — every provider goes through :class:`ProviderBudget`, so this is a
substitution rather than a rewrite.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

import httpx
from cachetools import TTLCache

from app.config import ProviderLimits
from app.logging import get_logger
from app.providers.base import (
    CircuitOpenError,
    ProviderError,
    RateLimitedError,
    UpstreamError,
)
from app.schemas.meta import CircuitState

logger = get_logger(__name__)

T = TypeVar("T")

# Status codes worth a retry: rate limiting and transient server-side failures.
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 522, 524})

BACKOFF_BASE_SECONDS = 0.25
BACKOFF_MAX_SECONDS = 8.0
# Never block a request longer than this waiting on our own bucket; fail fast and
# let the registry fall through to the next provider instead.
MAX_BUCKET_WAIT_SECONDS = 3.0

Clock = Callable[[], float]

# Set by ProviderBudget.cached() when a value came from the TTL cache. A
# ContextVar rather than an attribute because it must be correct under
# concurrency: each request runs in its own asyncio task, so each observes its
# own value instead of racing on shared provider state.
cache_hit_flag: ContextVar[bool] = ContextVar("provider_cache_hit", default=False)


class TokenBucket:
    """Async token bucket.

    Tokens accrue continuously at ``rate`` per second up to ``capacity``, so a
    burst is allowed after an idle period but the sustained rate is capped. The
    lock serialises the read-modify-write on the token count; without it two
    coroutines can both observe one remaining token and both proceed.
    """

    def __init__(
        self,
        rate: float,
        capacity: int,
        *,
        clock: Clock = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self.rate = rate
        self.capacity = max(capacity, 1)
        self._clock = clock
        # Waiting and measuring must come from the same time source. With `clock`
        # injected but the wait hard-coded to asyncio.sleep, the bucket sleeps
        # against wall time while refilling against a clock that never moved, so
        # it can never acquire after a wait — it burns `max_wait` and then raises.
        self._sleep = sleep
        self._tokens = float(self.capacity)
        self._updated_at = clock()
        self._lock = asyncio.Lock()

    @property
    def available(self) -> float:
        return self._tokens

    def _replenish(self) -> None:
        now = self._clock()
        elapsed = max(now - self._updated_at, 0.0)
        self._updated_at = now
        self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)

    async def acquire(self, *, max_wait: float = MAX_BUCKET_WAIT_SECONDS) -> float:
        """Consume one token, sleeping if necessary. Returns seconds waited.

        Raises :class:`RateLimitedError` when the required wait exceeds
        ``max_wait`` — a slow local queue should degrade to another provider
        rather than turn into request latency.
        """
        waited = 0.0
        while True:
            async with self._lock:
                self._replenish()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return waited
                deficit = 1.0 - self._tokens
                sleep_for = deficit / self.rate

            if waited + sleep_for > max_wait:
                raise RateLimitedError(
                    f"local rate limit would require {waited + sleep_for:.2f}s "
                    f"(max {max_wait:.2f}s)"
                )
            await self._sleep(sleep_for)
            waited += sleep_for


class CircuitBreaker:
    """Fail fast on a provider that is already known to be down.

    ``closed`` -> normal. After ``failure_threshold`` consecutive failures it
    trips ``open`` and rejects calls for ``reset_seconds``. It then allows a
    single ``half_open`` probe: success closes it, failure re-opens it for
    another full cooldown.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        reset_seconds: float = 60.0,
        clock: Clock = time.monotonic,
    ) -> None:
        self.failure_threshold = max(failure_threshold, 1)
        self.reset_seconds = reset_seconds
        self._clock = clock
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._probing = False

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    @property
    def state(self) -> CircuitState:
        if self._opened_at is None:
            return CircuitState.CLOSED
        if self._clock() - self._opened_at >= self.reset_seconds:
            return CircuitState.HALF_OPEN
        return CircuitState.OPEN

    @property
    def seconds_until_reset(self) -> float | None:
        if self._opened_at is None:
            return None
        remaining = self.reset_seconds - (self._clock() - self._opened_at)
        return max(remaining, 0.0)

    def allow(self) -> bool:
        """Whether a call may proceed. Consumes the half-open probe slot."""
        state = self.state
        if state is CircuitState.CLOSED:
            return True
        if state is CircuitState.HALF_OPEN:
            # Exactly one probe at a time, so a thundering herd cannot all slip
            # through the moment the cooldown expires.
            if self._probing:
                return False
            self._probing = True
            return True
        return False

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None
        self._probing = False

    def record_failure(self) -> None:
        self._probing = False
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.failure_threshold:
            # Restart the cooldown on every failure at or past the threshold,
            # including a failed half-open probe.
            self._opened_at = self._clock()

    def reset(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None
        self._probing = False


@dataclass
class ProviderMetrics:
    """Counters behind ``GET /api/v1/meta/providers``."""

    calls_made: int = 0
    calls_succeeded: int = 0
    calls_failed: int = 0
    cache_hits: int = 0
    rate_limit_waits: int = 0
    circuit_rejections: int = 0
    retries: int = 0
    last_error: str | None = None
    last_error_at: datetime | None = None
    last_success_at: datetime | None = None
    last_latency_ms: float | None = None
    _latency_total_ms: float = field(default=0.0, repr=False)

    @property
    def avg_latency_ms(self) -> float | None:
        if not self.calls_succeeded:
            return None
        return round(self._latency_total_ms / self.calls_succeeded, 2)

    def record_success(self, latency_ms: float) -> None:
        self.calls_succeeded += 1
        self.last_success_at = datetime.now(UTC)
        self.last_latency_ms = round(latency_ms, 2)
        self._latency_total_ms += latency_ms

    def record_failure(self, error: str, latency_ms: float | None = None) -> None:
        self.calls_failed += 1
        self.last_error = error[:500]
        self.last_error_at = datetime.now(UTC)
        if latency_ms is not None:
            self.last_latency_ms = round(latency_ms, 2)


def backoff_delay(attempt: int, *, jitter: Callable[[], float] = random.random) -> float:
    """Exponential backoff with full jitter.

    Full jitter (uniform over ``[0, computed]``) rather than a fixed delay: if
    several coroutines fail on the same upstream blip, an undithered schedule
    would retry them in lockstep and reproduce the spike.
    """
    # 2.0**attempt rather than 2**attempt: int.__pow__ is typed to return Any,
    # because a negative exponent yields a float. The float base makes the
    # result a float for every attempt, which is what the caller expects.
    ceiling = min(BACKOFF_BASE_SECONDS * 2.0**attempt, BACKOFF_MAX_SECONDS)
    return ceiling * jitter()


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(float(raw), 0.0)
    except ValueError:
        # The HTTP-date form is legal but rare here; ignore rather than guess.
        return None


class ProviderBudget:
    """Owns one provider's HTTP client, limiter, breaker, cache, and counters.

    Adapters do not touch httpx directly — they call :meth:`request_json` or
    :meth:`guarded`, which means rate limiting, retry, breaker accounting, and
    metrics are applied uniformly and cannot be forgotten in a new adapter.
    """

    def __init__(
        self,
        name: str,
        limits: ProviderLimits,
        *,
        base_url: str = "",
        headers: dict[str, str] | None = None,
        clock: Clock = time.monotonic,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.name = name
        self.limits = limits
        self.base_url = base_url.rstrip("/")
        self._headers = headers or {}
        self._clock = clock
        self._sleep = sleep

        self.bucket = TokenBucket(
            limits.requests_per_second, limits.burst, clock=clock, sleep=sleep
        )
        self.breaker = CircuitBreaker(
            failure_threshold=limits.circuit_failure_threshold,
            reset_seconds=limits.circuit_reset_seconds,
            clock=clock,
        )
        self.metrics = ProviderMetrics()

        # maxsize caps memory; a demo never has enough distinct keys to evict,
        # but an unbounded cache in a long-lived process is a leak by default.
        self._cache: TTLCache[str, Any] = TTLCache(
            maxsize=512, ttl=max(limits.cache_ttl_seconds, 1)
        )
        self._cache_lock = asyncio.Lock()
        self._client = client
        self._owns_client = client is None
        self._log = logger.bind(provider=name)

    # ── HTTP client ─────────────────────────────────────────────────────────
    @property
    def client(self) -> httpx.AsyncClient:
        """Lazily built, then reused so connections stay pooled.

        A fresh client per call would mean a fresh TLS handshake per call, which
        for these APIs costs more than the request itself.
        """
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=self._headers,
                timeout=httpx.Timeout(
                    self.limits.timeout_seconds,
                    connect=min(self.limits.timeout_seconds, 5.0),
                ),
                limits=httpx.Limits(
                    max_connections=self.limits.max_connections,
                    max_keepalive_connections=max(self.limits.max_connections // 2, 1),
                    keepalive_expiry=30.0,
                ),
                follow_redirects=True,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
        self._client = None

    # ── Cache ───────────────────────────────────────────────────────────────
    async def cached(self, key: str, factory: Callable[[], Awaitable[T]]) -> tuple[T, bool]:
        """Return ``(value, cache_hit)``, populating the TTL cache on a miss.

        The lock is held only for the two cache probes, never across ``factory``.
        Holding it across the upstream call would serialise every request through
        this provider — the token bucket already governs concurrency.
        """
        async with self._cache_lock:
            if key in self._cache:
                self.metrics.cache_hits += 1
                cache_hit_flag.set(True)
                return self._cache[key], True

        value = await factory()

        async with self._cache_lock:
            self._cache[key] = value
        return value, False

    def cache_clear(self) -> None:
        self._cache.clear()

    # ── Guarded execution ───────────────────────────────────────────────────
    async def guarded(self, operation: str, call: Callable[[], Awaitable[T]]) -> T:
        """Run ``call`` under the breaker, limiter, retry policy, and metrics.

        Used directly by adapters whose transport is not a plain JSON GET (the
        Helius DAS adapter POSTs JSON-RPC).
        """
        if not self.breaker.allow():
            self.metrics.circuit_rejections += 1
            remaining = self.breaker.seconds_until_reset or 0.0
            raise CircuitOpenError(
                f"circuit open for another {remaining:.1f}s "
                f"after {self.breaker.consecutive_failures} consecutive failures",
                provider=self.name,
            )

        last_error: ProviderError | None = None
        for attempt in range(self.limits.max_attempts):
            try:
                waited = await self.bucket.acquire()
            except RateLimitedError as exc:
                self.metrics.rate_limit_waits += 1
                self.breaker.record_failure()
                self.metrics.record_failure(str(exc))
                raise RateLimitedError(str(exc), provider=self.name) from exc

            if waited > 0:
                self.metrics.rate_limit_waits += 1

            self.metrics.calls_made += 1
            started = time.perf_counter()
            try:
                result = await call()
            except ProviderError as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000
                last_error = exc
                retryable = isinstance(exc, RateLimitedError | UpstreamError)
                is_last = attempt == self.limits.max_attempts - 1

                if not retryable or is_last:
                    self.breaker.record_failure()
                    self.metrics.record_failure(exc.reason, elapsed_ms)
                    self._log.warning(
                        "provider.call_failed",
                        operation=operation,
                        attempt=attempt + 1,
                        attempts=self.limits.max_attempts,
                        reason=exc.reason,
                        circuit_state=self.breaker.state.value,
                    )
                    raise
                # Retryable and attempts remain: back off, then try again. Note
                # we do NOT count this against the breaker — the breaker tracks
                # exhausted operations, not individual HTTP attempts.
                delay = getattr(exc, "retry_after", None) or backoff_delay(attempt)
                self.metrics.retries += 1
                self._log.info(
                    "provider.retrying",
                    operation=operation,
                    attempt=attempt + 1,
                    delay_seconds=round(delay, 3),
                    reason=exc.reason,
                )
                await self._sleep(min(delay, BACKOFF_MAX_SECONDS))
            except Exception as exc:  # noqa: BLE001 - normalise unexpected failures
                elapsed_ms = (time.perf_counter() - started) * 1000
                self.breaker.record_failure()
                self.metrics.record_failure(f"{type(exc).__name__}: {exc}", elapsed_ms)
                raise UpstreamError(
                    f"unexpected {type(exc).__name__}: {exc}", provider=self.name
                ) from exc
            else:
                elapsed_ms = (time.perf_counter() - started) * 1000
                self.breaker.record_success()
                self.metrics.record_success(elapsed_ms)
                self._log.debug(
                    "provider.call_ok", operation=operation, latency_ms=round(elapsed_ms, 1)
                )
                return result

        # Unreachable: the loop either returns or raises.
        raise last_error or UpstreamError("retries exhausted", provider=self.name)

    async def request_json(
        self,
        operation: str,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Perform an HTTP call and return parsed JSON, translating failures.

        Status-code mapping is where provider-specific behaviour would otherwise
        leak into adapters, so it happens once, here.
        """

        async def _call() -> Any:
            try:
                response = await self.client.request(
                    method, url, params=params, json=json_body, headers=headers
                )
            except httpx.TimeoutException as exc:
                raise UpstreamError(
                    f"timeout after {self.limits.timeout_seconds}s", provider=self.name
                ) from exc
            except httpx.HTTPError as exc:
                raise UpstreamError(f"transport error: {exc}", provider=self.name) from exc

            if response.status_code == 429:
                raise RateLimitedError(
                    "upstream returned 429",
                    provider=self.name,
                    retry_after=_retry_after_seconds(response),
                )
            if response.status_code in RETRYABLE_STATUS:
                raise UpstreamError(
                    f"upstream returned {response.status_code}", provider=self.name
                )
            if response.status_code in (401, 403):
                # Not retryable: the credential is wrong and will stay wrong.
                raise UpstreamError(
                    f"authentication rejected ({response.status_code})", provider=self.name
                )
            if response.status_code >= 400:
                raise UpstreamError(
                    f"upstream returned {response.status_code}: {response.text[:200]}",
                    provider=self.name,
                )

            try:
                return response.json()
            except ValueError as exc:
                raise UpstreamError("response body was not valid JSON", provider=self.name) from exc

        return await self.guarded(operation, _call)

    # ── Reporting ───────────────────────────────────────────────────────────
    def opens_at(self) -> datetime | None:
        remaining = self.breaker.seconds_until_reset
        if remaining is None or remaining <= 0:
            return None
        return datetime.now(UTC) + timedelta(seconds=remaining)
