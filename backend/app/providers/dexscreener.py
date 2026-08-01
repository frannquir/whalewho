"""DexScreener adapter — the default provider, no API key required.

Verified against the live API (July 2026):

* ``GET /tokens/v1/{chainId}/{addresses}`` returns a **bare JSON array** of pair
  objects (up to 30 comma-separated addresses per call).
* ``GET /latest/dex/tokens/{address}`` returns ``{"schemaVersion", "pairs": [...]}``
  — the older shape, kept here as a fallback because it accepts a single address
  and is occasionally warmer than the v1 route.
* ``GET /token-boosts/top/v1`` returns a bare array of *boost* records with only
  ``tokenAddress``/``chainId``/``description``/``icon``/``totalAmount`` — no
  prices at all, so trending has to be hydrated with a second call.

Two consequences worth knowing:

1. **DexScreener has no ``decimals`` field.** Every mapped model therefore leaves
   ``decimals`` as ``None``, and the repository layer must not overwrite a known
   value with it (see the COALESCE in ``TokenRepository.upsert``).
2. **DexScreener has no OHLCV endpoint**, so this provider does not claim the
   candles capability.

A token has many pairs; the numbers users expect ("the price of BONK") come from
the deepest pool, so we select the pair with the highest USD liquidity where the
requested mint is the *base* token.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.domain.amounts import quantize_price, quantize_usd, to_decimal
from app.logging import get_logger
from app.providers.base import (
    CAP_TOKEN_OVERVIEW,
    CAP_TRENDING,
    BaseProvider,
    UpstreamError,
)
from app.providers.budget import ProviderBudget
from app.schemas.tokens import TokenOverview, TokenSummary

logger = get_logger(__name__)

CHAIN = "solana"
# The batch route accepts at most 30 addresses per request.
MAX_BATCH_ADDRESSES = 30


def _nested(payload: Any, *path: str) -> Any:
    """Walk a chain of dict keys, tolerating missing or non-dict levels."""
    current = payload
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _pair_liquidity(pair: dict[str, Any]) -> float:
    value = to_decimal(_nested(pair, "liquidity", "usd"))
    return float(value) if value is not None else 0.0


def choose_primary_pair(pairs: list[dict[str, Any]], mint: str) -> dict[str, Any] | None:
    """Pick the deepest Solana pair in which ``mint`` is the base token.

    Filtering on ``baseToken.address`` matters: a search for a mint also returns
    pairs where it is the *quote* asset, and reading ``priceUsd`` off one of those
    would report the price of the other side of the pool.
    """
    candidates = [
        pair
        for pair in pairs
        if isinstance(pair, dict)
        and pair.get("chainId") == CHAIN
        and _nested(pair, "baseToken", "address") == mint
    ]
    if not candidates:
        return None
    return max(candidates, key=_pair_liquidity)


def _first_social(pair: dict[str, Any], social_type: str) -> str | None:
    socials = _nested(pair, "info", "socials")
    if not isinstance(socials, list):
        return None
    for entry in socials:
        if isinstance(entry, dict) and entry.get("type") == social_type:
            url = entry.get("url")
            return url if isinstance(url, str) else None
    return None


def _first_website(pair: dict[str, Any]) -> str | None:
    websites = _nested(pair, "info", "websites")
    if not isinstance(websites, list):
        return None
    for entry in websites:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url")
        if isinstance(url, str):
            return url
    return None


def _summary_fields(pair: dict[str, Any]) -> dict[str, Any]:
    return {
        "mint": _nested(pair, "baseToken", "address"),
        "symbol": _nested(pair, "baseToken", "symbol"),
        "name": _nested(pair, "baseToken", "name"),
        # DexScreener does not expose on-chain decimals.
        "decimals": None,
        "logo_uri": _nested(pair, "info", "imageUrl"),
        "price_usd": quantize_price(pair.get("priceUsd")),
        "price_change_24h": to_decimal(_nested(pair, "priceChange", "h24")),
        "volume_24h_usd": quantize_usd(_nested(pair, "volume", "h24")),
        "market_cap_usd": quantize_usd(pair.get("marketCap")),
        "liquidity_usd": quantize_usd(_nested(pair, "liquidity", "usd")),
    }


def map_pair_to_summary(pair: dict[str, Any], *, rank: int | None = None) -> TokenSummary | None:
    fields = _summary_fields(pair)
    if not fields["mint"]:
        return None
    return TokenSummary(**fields, rank=rank)


def map_pair_to_overview(pair: dict[str, Any]) -> TokenOverview | None:
    fields = _summary_fields(pair)
    if not fields["mint"]:
        return None

    created_at = None
    created_ms = pair.get("pairCreatedAt")
    if isinstance(created_ms, int | float) and created_ms > 0:
        created_at = datetime.fromtimestamp(created_ms / 1000, tz=UTC)

    return TokenOverview(
        **fields,
        fdv_usd=quantize_usd(pair.get("fdv")),
        buys_24h=_nested(pair, "txns", "h24", "buys"),
        sells_24h=_nested(pair, "txns", "h24", "sells"),
        primary_dex=pair.get("dexId"),
        pair_address=pair.get("pairAddress"),
        pair_created_at=created_at,
        website=_first_website(pair),
        twitter=_first_social(pair, "twitter"),
    )


class DexScreenerProvider(BaseProvider):
    """Keyless market data. This is why the app works on a fresh clone."""

    name = "dexscreener"
    requires_api_key = False
    supports = frozenset({CAP_TOKEN_OVERVIEW, CAP_TRENDING})

    def __init__(self, settings: Settings, *, budget: ProviderBudget | None = None) -> None:
        self._settings = settings
        self.budget = budget or ProviderBudget(
            self.name,
            settings.limits_for(self.name),
            base_url=settings.dexscreener_base_url,
            headers={"Accept": "application/json"},
        )
        self._log = logger.bind(provider=self.name)

    async def aclose(self) -> None:
        await self.budget.aclose()

    # ── Capabilities ────────────────────────────────────────────────────────
    async def get_token_overview(self, mint: str) -> TokenOverview | None:
        async def fetch() -> TokenOverview | None:
            pairs = await self._fetch_pairs([mint])
            pair = choose_primary_pair(pairs, mint)
            if pair is None:
                # Asked and answered: DexScreener indexes no Solana pool for this
                # mint. That is a real "not found", not a provider failure, so we
                # return None instead of raising and triggering a fallthrough.
                self._log.info("dexscreener.token_not_indexed", mint=mint)
                return None
            return map_pair_to_overview(pair)

        value, _ = await self.budget.cached(f"overview:{mint}", fetch)
        return value

    async def get_trending_tokens(self, limit: int) -> list[TokenSummary]:
        async def fetch() -> list[TokenSummary]:
            boosted = await self.budget.request_json(
                "trending.boosts", "GET", "/token-boosts/top/v1"
            )
            if not isinstance(boosted, list):
                raise UpstreamError("expected a JSON array of boosts", provider=self.name)

            # Boost records carry no prices, so collect the Solana mints in rank
            # order and hydrate them with the batch pair endpoint.
            mints: list[str] = []
            seen: set[str] = set()
            for entry in boosted:
                if not isinstance(entry, dict) or entry.get("chainId") != CHAIN:
                    continue
                address = entry.get("tokenAddress")
                if isinstance(address, str) and address not in seen:
                    seen.add(address)
                    mints.append(address)
                if len(mints) >= max(limit, 1):
                    break

            if not mints:
                raise UpstreamError("no Solana tokens in the boost list", provider=self.name)

            pairs = await self._fetch_pairs(mints)
            summaries: list[TokenSummary] = []
            for mint in mints:
                pair = choose_primary_pair(pairs, mint)
                if pair is None:
                    continue
                summary = map_pair_to_summary(pair, rank=len(summaries) + 1)
                if summary is not None:
                    summaries.append(summary)
            return summaries[:limit]

        value, _ = await self.budget.cached(f"trending:{limit}", fetch)
        return value

    # ── Transport ───────────────────────────────────────────────────────────
    async def _fetch_pairs(self, mints: list[str]) -> list[dict[str, Any]]:
        """Fetch pair objects for up to 30 mints, batching as needed."""
        collected: list[dict[str, Any]] = []
        for start in range(0, len(mints), MAX_BATCH_ADDRESSES):
            batch = mints[start : start + MAX_BATCH_ADDRESSES]
            payload = await self.budget.request_json(
                "tokens.batch", "GET", f"/tokens/v1/{CHAIN}/{','.join(batch)}"
            )
            collected.extend(_coerce_pairs(payload, provider=self.name))
        return collected


def _coerce_pairs(payload: Any, *, provider: str) -> list[dict[str, Any]]:
    """Accept both DexScreener response shapes.

    ``/tokens/v1/...`` yields a bare array; ``/latest/dex/tokens/...`` wraps it in
    ``{"pairs": [...]}``. A ``null`` ``pairs`` is DexScreener's way of saying "no
    match", which is empty rather than broken.
    """
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        pairs = payload.get("pairs")
        if pairs is None:
            return []
        if isinstance(pairs, list):
            return [item for item in pairs if isinstance(item, dict)]
    raise UpstreamError("unexpected pairs payload shape", provider=provider)
