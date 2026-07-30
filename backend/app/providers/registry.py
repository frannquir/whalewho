"""Capability routing with graceful degradation.

The registry is the only component that knows more than one provider exists. It
maps a capability to an ordered chain of providers, tries them in turn, and ends
every chain at the fixture provider — so a caller either gets data or gets an
exception that is genuinely its own fault (a bad address, a bad cursor), never a
502 because an upstream had a bad minute.

What counts as "try the next one":

* :class:`ProviderError` and its subclasses — not configured, rate limited,
  circuit open, timeout, 5xx, unparseable body.
* An empty result, but only where empty is useless (trending, candles). An empty
  *wallet* is a real answer and is returned as-is.

What does not:

* ``None`` from ``get_token_overview`` — that is an authoritative "no such
  token", and masking it with fixture data would turn a 404 into a lie.
* ``ValueError`` — a malformed cursor is a client error and must reach the
  router as a 422.

Every fallthrough is logged with the provider, the next provider, and the reason.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.logging import get_logger
from app.providers.base import (
    ALL_CAPABILITIES,
    CAP_TOKEN_OHLCV,
    CAP_TOKEN_OVERVIEW,
    CAP_TRENDING,
    CAP_WALLET_HOLDINGS,
    CAP_WALLET_TRADES,
    BaseProvider,
    MarketDataProvider,
    NotConfiguredError,
    NotSupportedError,
    ProviderError,
)
from app.providers.birdeye import BirdeyeProvider
from app.providers.budget import cache_hit_flag
from app.providers.dexscreener import DexScreenerProvider
from app.providers.fixtures import FixtureProvider
from app.providers.helius import HeliusProvider
from app.schemas.common import Meta, Source
from app.schemas.meta import (
    CircuitState,
    ProviderCapability,
    ProvidersPanel,
    ProviderStatus,
)

logger = get_logger(__name__)

SNAPSHOT_NAME = "snapshot"

# Capabilities where an empty result is worthless and should trigger a
# fallthrough rather than being served as-is.
EMPTY_IS_FAILURE: frozenset[str] = frozenset({CAP_TRENDING, CAP_TOKEN_OHLCV})


@dataclass(slots=True)
class Resolution[T]:
    """A resolved value plus the provenance needed to build :class:`Meta`."""

    value: T
    source: Source
    cache_hit: bool = False
    stale: bool = False
    degraded_from: list[str] = field(default_factory=list)
    snapshot_captured_at: datetime | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_meta(self) -> Meta:
        return Meta(
            source=self.source,
            fetched_at=self.fetched_at,
            cache_hit=self.cache_hit,
            stale=self.stale,
            snapshot_captured_at=self.snapshot_captured_at,
            degraded_from=self.degraded_from or None,
        )


def _is_empty(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, str | bytes) and len(value) == 0


class ProviderRegistry:
    """Builds the provider set and routes capability calls through it."""

    def __init__(
        self,
        settings: Settings,
        *,
        providers: Sequence[BaseProvider] | None = None,
        fixture_provider: FixtureProvider | None = None,
    ) -> None:
        self.settings = settings
        self.fixture_provider = fixture_provider or FixtureProvider()

        if providers is None:
            providers = [
                DexScreenerProvider(settings),
                BirdeyeProvider(settings),
                HeliusProvider(settings),
            ]
        self._providers: dict[str, BaseProvider] = {
            provider.name: provider for provider in providers
        }
        self._disabled_reasons: dict[str, str] = {}
        for provider in self._providers.values():
            reason = self._disabled_reason(provider)
            if reason:
                self._disabled_reasons[provider.name] = reason

        # Remembers which provider last answered a given key, so a response
        # served from a still-fresh Postgres row can report the right source.
        # In-process only; after a restart we fall back to the chain's primary.
        self._last_source: dict[str, Source] = {}
        self._log = logger.bind(component="registry")

    # ── Provider set ────────────────────────────────────────────────────────
    def _disabled_reason(self, provider: BaseProvider) -> str | None:
        if provider.requires_api_key:
            if self.settings.demo_mode:
                return "demo mode is enabled; credentialed providers are not called"
            if not self._has_credentials(provider.name):
                return f"{provider.name.upper()}_API_KEY is not set"
        elif self.settings.demo_mode:
            return "demo mode is enabled; all live providers are bypassed"
        return None

    def _has_credentials(self, name: str) -> bool:
        return bool(
            {
                "helius": self.settings.helius_api_key,
                "birdeye": self.settings.birdeye_api_key,
            }.get(name, True)
        )

    def is_enabled(self, name: str) -> bool:
        return name not in self._disabled_reasons

    def chain_for(self, capability: str) -> list[BaseProvider]:
        """Ordered providers to attempt for ``capability``, ending in the fixtures.

        Disabled providers and providers that do not declare the capability are
        filtered out here, so the resolve loop never has to think about either.
        """
        if capability not in ALL_CAPABILITIES:
            raise ValueError(f"unknown capability: {capability}")

        chain: list[BaseProvider] = []
        for name in self.settings.provider_order.get(capability, []):
            provider = self._providers.get(name)
            if provider is None:
                continue
            if not self.is_enabled(name):
                continue
            if capability not in provider.supports:
                # Configuration says to use it but the adapter does not implement
                # it — worth surfacing, since it is almost always a config typo.
                self._log.warning(
                    "registry.capability_not_supported",
                    capability=capability,
                    provider=name,
                )
                continue
            chain.append(provider)

        chain.append(self.fixture_provider)
        return chain

    def routing_table(self) -> dict[str, list[str]]:
        return {
            capability: [provider.name for provider in self.chain_for(capability)]
            for capability in sorted(ALL_CAPABILITIES)
        }

    # ── Resolution ──────────────────────────────────────────────────────────
    async def resolve(
        self,
        capability: str,
        *args: Any,
        cache_key: str | None = None,
        allow_empty: bool | None = None,
        **kwargs: Any,
    ) -> Resolution[Any]:
        """Call ``capability`` across its chain, returning the first good answer."""
        chain = self.chain_for(capability)
        if allow_empty is None:
            allow_empty = capability not in EMPTY_IS_FAILURE

        failures: list[str] = []

        for index, provider in enumerate(chain):
            is_last = index == len(chain) - 1
            next_provider = chain[index + 1].name if not is_last else None

            method = getattr(provider, capability)
            token = cache_hit_flag.set(False)
            try:
                value = await method(*args, **kwargs)
            except NotSupportedError as exc:
                self._log_fallthrough(capability, provider.name, next_provider, exc.reason)
                failures.append(provider.name)
                continue
            except NotConfiguredError as exc:
                self._log_fallthrough(capability, provider.name, next_provider, exc.reason)
                failures.append(provider.name)
                continue
            except ProviderError as exc:
                self._log_fallthrough(capability, provider.name, next_provider, exc.reason)
                failures.append(provider.name)
                continue
            finally:
                cache_hit = cache_hit_flag.get()
                cache_hit_flag.reset(token)

            if value is None:
                if provider is self.fixture_provider:
                    # Even the fixtures had nothing; report the miss honestly.
                    return self._build(
                        capability, provider, None, cache_hit, failures, cache_key
                    )
                # An authoritative "no such token". Do not degrade to fixtures —
                # a 404 is the correct answer and inventing data would hide it.
                self._log.info(
                    "registry.not_found",
                    capability=capability,
                    provider=provider.name,
                )
                return self._build(capability, provider, None, cache_hit, failures, cache_key)

            if _is_empty(value) and not allow_empty and not is_last:
                self._log_fallthrough(
                    capability, provider.name, next_provider, "returned an empty result"
                )
                failures.append(provider.name)
                continue

            return self._build(capability, provider, value, cache_hit, failures, cache_key)

        # chain_for always appends the fixture provider, so this is unreachable
        # unless that provider itself raised — which is a packaging bug.
        raise RuntimeError(f"provider chain for {capability} was exhausted")

    def _build(
        self,
        capability: str,
        provider: BaseProvider,
        value: Any,
        cache_hit: bool,
        failures: list[str],
        cache_key: str | None,
    ) -> Resolution[Any]:
        source = Source(provider.name)
        is_snapshot = provider is self.fixture_provider

        if not is_snapshot and cache_key:
            self._last_source[f"{capability}:{cache_key}"] = source

        if failures:
            self._log.info(
                "registry.degraded",
                capability=capability,
                served_by=provider.name,
                skipped=failures,
            )

        return Resolution(
            value=value,
            source=source,
            cache_hit=cache_hit,
            stale=is_snapshot,
            degraded_from=list(failures),
            snapshot_captured_at=self.fixture_provider.captured_at if is_snapshot else None,
        )

    def _log_fallthrough(
        self, capability: str, provider: str, next_provider: str | None, reason: str
    ) -> None:
        self._log.warning(
            "registry.fallthrough",
            capability=capability,
            provider=provider,
            next_provider=next_provider or "<none>",
            reason=reason,
        )

    # ── Source attribution for database-served reads ────────────────────────
    def last_source(self, capability: str, cache_key: str) -> Source | None:
        return self._last_source.get(f"{capability}:{cache_key}")

    def primary_source(self, capability: str) -> Source:
        """Best guess at who owns a capability, for rows we did not fetch ourselves.

        The ``tokens``/``wallets`` tables intentionally have no ``source`` column
        (Postgres is a cache, and the schema stays slim), so when a fresh row is
        served without a provider call we attribute it to the head of the chain.
        After a restart that is a guess; within a process ``last_source`` has the
        real answer.
        """
        chain = self.chain_for(capability)
        return Source(chain[0].name)

    def source_for_cached(self, capability: str, cache_key: str) -> Source:
        return self.last_source(capability, cache_key) or self.primary_source(capability)

    def cached_meta(self, capability: str, cache_key: str, fetched_at: datetime) -> Meta:
        """Build :class:`Meta` for a response served from a fresh database row."""
        source = self.source_for_cached(capability, cache_key)
        return Meta(
            source=source,
            fetched_at=fetched_at,
            cache_hit=True,
            stale=source is Source.SNAPSHOT,
            snapshot_captured_at=(
                self.fixture_provider.captured_at if source is Source.SNAPSHOT else None
            ),
        )

    # ── Lifecycle and reporting ─────────────────────────────────────────────
    def preload_fixtures(self) -> int:
        return self.fixture_provider.preload()

    async def aclose(self) -> None:
        for provider in self._providers.values():
            await provider.aclose()

    def status_panel(self) -> ProvidersPanel:
        """Per-provider health for ``GET /api/v1/meta/providers``."""
        routing = self.routing_table()
        priorities: dict[str, dict[str, int]] = {}
        for capability, names in routing.items():
            for position, name in enumerate(names, start=1):
                priorities.setdefault(name, {})[capability] = position

        statuses: list[ProviderStatus] = [
            self._status_for(provider, priorities.get(provider.name, {}))
            for provider in self._providers.values()
        ]
        statuses.append(
            self._snapshot_status(priorities.get(SNAPSHOT_NAME, {}))
        )
        return ProvidersPanel(
            demo_mode=self.settings.demo_mode, providers=statuses, routing=routing
        )

    def _capabilities_for(
        self, provider: BaseProvider, priorities: dict[str, int]
    ) -> list[ProviderCapability]:
        return [
            ProviderCapability(
                name=capability,
                supported=capability in provider.supports,
                priority=priorities.get(capability),
            )
            for capability in sorted(ALL_CAPABILITIES)
        ]

    def _status_for(
        self, provider: BaseProvider, priorities: dict[str, int]
    ) -> ProviderStatus:
        budget = getattr(provider, "budget", None)
        metrics = budget.metrics if budget else None
        reason = self._disabled_reasons.get(provider.name)

        return ProviderStatus(
            name=provider.name,
            enabled=reason is None,
            requires_api_key=provider.requires_api_key,
            has_credentials=self._has_credentials(provider.name),
            disabled_reason=reason,
            circuit_state=budget.breaker.state if budget else CircuitState.CLOSED,
            consecutive_failures=budget.breaker.consecutive_failures if budget else 0,
            opens_at=budget.opens_at() if budget else None,
            calls_made=metrics.calls_made if metrics else 0,
            calls_succeeded=metrics.calls_succeeded if metrics else 0,
            calls_failed=metrics.calls_failed if metrics else 0,
            cache_hits=metrics.cache_hits if metrics else 0,
            rate_limit_waits=metrics.rate_limit_waits if metrics else 0,
            circuit_rejections=metrics.circuit_rejections if metrics else 0,
            last_error=metrics.last_error if metrics else None,
            last_error_at=metrics.last_error_at if metrics else None,
            last_success_at=metrics.last_success_at if metrics else None,
            last_latency_ms=metrics.last_latency_ms if metrics else None,
            avg_latency_ms=metrics.avg_latency_ms if metrics else None,
            requests_per_second=(
                budget.limits.requests_per_second
                if budget
                else self.settings.limits_for(provider.name).requests_per_second
            ),
            capabilities=self._capabilities_for(provider, priorities),
        )

    def _snapshot_status(self, priorities: dict[str, int]) -> ProviderStatus:
        """The fixture provider has no HTTP budget; it is always available."""
        return ProviderStatus(
            name=SNAPSHOT_NAME,
            enabled=True,
            requires_api_key=False,
            has_credentials=True,
            disabled_reason=None,
            circuit_state=CircuitState.CLOSED,
            consecutive_failures=0,
            opens_at=None,
            calls_made=0,
            calls_succeeded=0,
            calls_failed=0,
            cache_hits=0,
            rate_limit_waits=0,
            circuit_rejections=0,
            last_error=None,
            last_error_at=None,
            last_success_at=None,
            last_latency_ms=None,
            avg_latency_ms=None,
            requests_per_second=0.0,
            capabilities=self._capabilities_for(self.fixture_provider, priorities),
        )


__all__ = [
    "CAP_TOKEN_OHLCV",
    "CAP_TOKEN_OVERVIEW",
    "CAP_TRENDING",
    "CAP_WALLET_HOLDINGS",
    "CAP_WALLET_TRADES",
    "MarketDataProvider",
    "ProviderRegistry",
    "Resolution",
]
