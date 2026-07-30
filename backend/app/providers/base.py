"""The provider contract.

Every upstream data source implements :class:`MarketDataProvider`. Two rules make
the registry's job simple:

1. A provider declares its real capabilities in ``supports``. Calling anything
   outside that set raises :class:`NotSupportedError`. It never returns ``None``
   for "I can't do that" — ``None`` means "asked, and there is no such token",
   which is a genuinely different answer and deserves a different code path.
2. Failures raise :class:`ProviderError` subclasses. The registry treats those as
   "try the next provider"; anything else is a bug and propagates.
"""

from __future__ import annotations

from typing import NoReturn, Protocol, runtime_checkable

from app.schemas.tokens import Candle, TokenOverview, TokenSummary
from app.schemas.wallets import Holding, TradePage

# Capability names are the method names, so routing config reads as the API does.
CAP_TOKEN_OVERVIEW = "get_token_overview"
CAP_TOKEN_OHLCV = "get_token_ohlcv"
CAP_TRENDING = "get_trending_tokens"
CAP_WALLET_HOLDINGS = "get_wallet_holdings"
CAP_WALLET_TRADES = "get_wallet_trades"

ALL_CAPABILITIES: frozenset[str] = frozenset(
    {
        CAP_TOKEN_OVERVIEW,
        CAP_TOKEN_OHLCV,
        CAP_TRENDING,
        CAP_WALLET_HOLDINGS,
        CAP_WALLET_TRADES,
    }
)


class ProviderError(Exception):
    """Base class for anything that should trigger a fallthrough."""

    def __init__(self, message: str, *, provider: str | None = None) -> None:
        super().__init__(message)
        self.provider = provider

    @property
    def reason(self) -> str:
        return f"{type(self).__name__}: {self}"


class NotSupportedError(ProviderError):
    """This provider does not implement the requested capability."""


class NotConfiguredError(ProviderError):
    """Required credentials are missing, so the call was never attempted."""


class RateLimitedError(ProviderError):
    """Upstream returned 429, or our own token bucket refused to wait longer."""

    def __init__(
        self, message: str, *, provider: str | None = None, retry_after: float | None = None
    ) -> None:
        super().__init__(message, provider=provider)
        self.retry_after = retry_after


class UpstreamError(ProviderError):
    """Transport failure, timeout, 5xx, or an unparseable response body."""


class CircuitOpenError(ProviderError):
    """The local circuit breaker is open; we skipped the call deliberately."""


@runtime_checkable
class MarketDataProvider(Protocol):
    """Structural contract for a market-data source.

    Implementations are free to support any subset of these methods; ``supports``
    is the single source of truth for which.
    """

    name: str
    supports: frozenset[str]

    async def get_token_overview(self, mint: str) -> TokenOverview | None:
        """Full detail for one token, or ``None`` if the provider has no such token."""
        ...

    async def get_token_ohlcv(self, mint: str, interval: str, limit: int) -> list[Candle]:
        """Up to ``limit`` most recent candles, oldest first."""
        ...

    async def get_trending_tokens(self, limit: int) -> list[TokenSummary]:
        """Currently trending tokens, most notable first."""
        ...

    async def get_wallet_holdings(self, address: str) -> list[Holding]:
        """Every priced token position in the wallet, largest USD value first."""
        ...

    async def get_wallet_trades(self, address: str, limit: int, cursor: str | None) -> TradePage:
        """One cursor-paginated page of the wallet's swap history, newest first."""
        ...


class BaseProvider:
    """Convenience base that rejects every capability by default.

    Adapters subclass this and override only the methods they actually implement,
    so a capability that is missing from ``supports`` cannot silently return
    ``None`` — it raises :class:`NotSupportedError` from the inherited stub. That
    keeps ``supports`` honest without a metaclass or a registry of decorators.
    """

    name: str = "base"
    supports: frozenset[str] = frozenset()
    requires_api_key: bool = False

    def _reject(self, capability: str) -> NoReturn:
        raise NotSupportedError(
            f"{self.name} does not support {capability}", provider=self.name
        )

    async def get_token_overview(self, mint: str) -> TokenOverview | None:
        self._reject(CAP_TOKEN_OVERVIEW)

    async def get_token_ohlcv(self, mint: str, interval: str, limit: int) -> list[Candle]:
        self._reject(CAP_TOKEN_OHLCV)

    async def get_trending_tokens(self, limit: int) -> list[TokenSummary]:
        self._reject(CAP_TRENDING)

    async def get_wallet_holdings(self, address: str) -> list[Holding]:
        self._reject(CAP_WALLET_HOLDINGS)

    async def get_wallet_trades(self, address: str, limit: int, cursor: str | None) -> TradePage:
        self._reject(CAP_WALLET_TRADES)

    async def aclose(self) -> None:
        """Release transport resources. Overridden by HTTP-backed adapters."""
        return None


__all__ = [
    "ALL_CAPABILITIES",
    "CAP_TOKEN_OHLCV",
    "CAP_TOKEN_OVERVIEW",
    "CAP_TRENDING",
    "CAP_WALLET_HOLDINGS",
    "CAP_WALLET_TRADES",
    "BaseProvider",
    "Candle",
    "CircuitOpenError",
    "Holding",
    "MarketDataProvider",
    "NotConfiguredError",
    "NotSupportedError",
    "ProviderError",
    "RateLimitedError",
    "TokenOverview",
    "TokenSummary",
    "TradePage",
    "UpstreamError",
]
