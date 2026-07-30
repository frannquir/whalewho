"""Helius adapter — wallet holdings (DAS) and wallet trade history (Enhanced TXs).

Verified against the Helius docs (last updated 2026-02-03 / 2026-05-18):

**Holdings** — JSON-RPC 2.0 POST to ``https://mainnet.helius-rpc.com/?api-key=KEY``::

    {"jsonrpc": "2.0", "id": "...", "method": "getAssetsByOwner",
     "params": {"ownerAddress": ..., "page": 1, "limit": 1000,
                "displayOptions": {"showFungible": true, "showNativeBalance": true}}}

The parameter key is ``displayOptions`` — some mirrors document ``options``, but
the current official docs use ``displayOptions``. Pagination is **1-based**.
The result carries ``items[]`` plus a top-level ``nativeBalance``; per-item price
data lives at ``token_info.price_info.price_per_token``.

**Trades** — ``GET /v0/addresses/{address}/transactions`` with ``api-key``,
``limit`` (1-100), ``type=SWAP``, and ``before-signature`` for backwards
pagination. Swap legs come from ``events.swap``, where token amounts are *raw*
strings under ``rawTokenAmount.tokenAmount`` alongside ``decimals`` — which is
exactly the raw-plus-decimals pair this codebase stores, so no float ever enters.

Note that JSON-RPC reports application errors with HTTP 200 and an ``error``
member, so the status code alone is not a success signal.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.config import Settings
from app.domain.amounts import (
    WRAPPED_SOL_MINT,
    lamports_to_sol,
    quantize_price,
    quantize_usd,
    raw_to_ui,
    to_decimal,
    to_raw_int,
)
from app.domain.cursor import CursorError, decode_cursor, encode_cursor
from app.domain.swaps import ClassifiedTrade, SwapEvent, SwapLeg, classify_swap
from app.logging import get_logger
from app.providers.base import (
    CAP_WALLET_HOLDINGS,
    CAP_WALLET_TRADES,
    BaseProvider,
    NotConfiguredError,
    UpstreamError,
)
from app.providers.budget import ProviderBudget
from app.schemas.common import PageInfo
from app.schemas.wallets import Holding, Trade, TradePage

logger = get_logger(__name__)

SOL_DECIMALS = 9
MAX_DAS_LIMIT = 1000
MAX_TX_LIMIT = 100
FUNGIBLE_INTERFACES = frozenset({"FungibleToken", "FungibleAsset"})


def _nested(payload: Any, *path: str) -> Any:
    current = payload
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


# ── DAS mapping ─────────────────────────────────────────────────────────────
def map_asset_to_holding(asset: dict[str, Any]) -> Holding | None:
    """Map one DAS asset to a :class:`Holding`, skipping NFTs and dust.

    NFTs are filtered out because this is a market-analytics API: a 1-of-1 with
    no price feed would land in the portfolio total as a zero and add noise.
    """
    if asset.get("interface") not in FUNGIBLE_INTERFACES:
        return None

    token_info = asset.get("token_info")
    if not isinstance(token_info, dict):
        return None

    mint = asset.get("id")
    amount_raw = to_raw_int(token_info.get("balance"))
    decimals = token_info.get("decimals")

    if not isinstance(mint, str) or amount_raw is None or not isinstance(decimals, int):
        return None
    if amount_raw <= 0:
        return None

    price = quantize_price(_nested(token_info, "price_info", "price_per_token"))
    # Prefer the provider's own total when present — it is computed against the
    # same price snapshot, so recomputing could disagree at the last cent.
    value_usd = quantize_usd(_nested(token_info, "price_info", "total_price"))
    if value_usd is None and price is not None:
        value_usd = quantize_usd(raw_to_ui(amount_raw, decimals) * price)

    return Holding(
        mint=mint,
        symbol=token_info.get("symbol") or _nested(asset, "content", "metadata", "symbol"),
        name=_nested(asset, "content", "metadata", "name"),
        decimals=decimals,
        logo_uri=_nested(asset, "content", "links", "image"),
        amount_raw=Decimal(amount_raw),
        amount=raw_to_ui(amount_raw, decimals),
        price_usd=price,
        value_usd=value_usd,
    )


def map_native_balance(native: Any) -> Holding | None:
    """Represent native SOL as a synthetic holding.

    The Protocol returns ``list[Holding]`` with nowhere to put a native balance,
    so SOL rides along as an entry keyed by the wrapped-SOL mint. The wallet
    service pulls it back out to populate ``wallets.sol_balance_raw``, and it
    stays in the holdings list because users expect SOL in their portfolio.
    """
    if not isinstance(native, dict):
        return None
    lamports = to_raw_int(native.get("lamports"))
    if lamports is None or lamports <= 0:
        return None

    price = quantize_price(native.get("price_per_sol"))
    value_usd = quantize_usd(native.get("total_price"))
    if value_usd is None and price is not None:
        value_usd = quantize_usd(lamports_to_sol(lamports) * price)

    return Holding(
        mint=WRAPPED_SOL_MINT,
        symbol="SOL",
        name="Solana",
        decimals=SOL_DECIMALS,
        logo_uri=None,
        amount_raw=Decimal(lamports),
        amount=lamports_to_sol(lamports),
        price_usd=price,
        value_usd=value_usd,
    )


# ── Enhanced-transaction mapping ────────────────────────────────────────────
def _legs(entries: Any) -> tuple[SwapLeg, ...]:
    """Build swap legs from a ``tokenInputs``/``tokenOutputs`` array."""
    legs: list[SwapLeg] = []
    if not isinstance(entries, list):
        return ()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        mint = entry.get("mint")
        raw = to_decimal(_nested(entry, "rawTokenAmount", "tokenAmount"))
        decimals = _nested(entry, "rawTokenAmount", "decimals")
        if not isinstance(mint, str) or raw is None or not isinstance(decimals, int):
            continue
        # Balance *changes* can be signed; a leg is a magnitude and its direction
        # is already encoded by which array it came from.
        legs.append(SwapLeg(mint=mint, raw_amount=abs(raw), decimals=decimals))
    return tuple(legs)


def _native_amount(entry: Any, wallet: str) -> Decimal:
    """Lamports from a ``nativeInput``/``nativeOutput`` object.

    Only counted when the account is the wallet we asked about, so an
    intermediate routing hop is not mistaken for the user's own SOL movement.
    """
    if not isinstance(entry, dict):
        return Decimal(0)
    if entry.get("account") not in (None, wallet):
        return Decimal(0)
    return to_decimal(entry.get("amount"), Decimal(0)) or Decimal(0)


def parse_swap_transaction(tx: dict[str, Any], wallet: str) -> list[ClassifiedTrade]:
    """Turn one enhanced transaction into classified trades.

    Returns an empty list for anything that is not a parseable swap — the
    ``type=SWAP`` filter is upstream's classification, and we still verify that
    the payload actually contains swap legs.
    """
    signature = tx.get("signature")
    timestamp = tx.get("timestamp")
    if not isinstance(signature, str) or not isinstance(timestamp, int | float):
        return []

    swap = _nested(tx, "events", "swap")
    if not isinstance(swap, dict):
        return []

    event = SwapEvent(
        signature=signature,
        block_time=datetime.fromtimestamp(int(timestamp), tz=UTC),
        wallet=wallet,
        token_inputs=_legs(swap.get("tokenInputs")),
        token_outputs=_legs(swap.get("tokenOutputs")),
        native_input_lamports=_native_amount(swap.get("nativeInput"), wallet),
        native_output_lamports=_native_amount(swap.get("nativeOutput"), wallet),
    )
    return classify_swap(event)


def classified_to_trade(trade: ClassifiedTrade) -> Trade:
    return Trade(
        signature=trade.signature,
        mint=trade.mint,
        symbol=None,  # Enriched from the tokens cache by the service layer.
        decimals=trade.decimals,
        side=trade.side,
        amount_raw=trade.amount_raw,
        amount=raw_to_ui(trade.amount_raw, trade.decimals),
        sol_amount_raw=trade.sol_amount_raw,
        sol_amount=lamports_to_sol(trade.sol_amount_raw),
        usd_value=None,  # Helius does not price swaps; the service does.
        block_time=trade.block_time,
    )


class HeliusProvider(BaseProvider):
    """Requires ``HELIUS_API_KEY``; the only source of wallet data."""

    name = "helius"
    requires_api_key = True
    supports = frozenset({CAP_WALLET_HOLDINGS, CAP_WALLET_TRADES})

    def __init__(self, settings: Settings, *, budget: ProviderBudget | None = None) -> None:
        self._settings = settings
        self._api_key = settings.helius_api_key
        self.budget = budget or ProviderBudget(
            self.name,
            settings.limits_for(self.name),
            base_url=settings.helius_base_url,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        self._log = logger.bind(provider=self.name)

    async def aclose(self) -> None:
        await self.budget.aclose()

    def _require_key(self) -> None:
        if not self._api_key:
            raise NotConfiguredError("HELIUS_API_KEY is not set", provider=self.name)

    # ── Holdings ────────────────────────────────────────────────────────────
    async def get_wallet_holdings(self, address: str) -> list[Holding]:
        self._require_key()

        async def fetch() -> list[Holding]:
            payload = await self.budget.request_json(
                "getAssetsByOwner",
                "POST",
                "/",
                params={"api-key": self._api_key},
                json_body={
                    "jsonrpc": "2.0",
                    "id": uuid.uuid4().hex,
                    "method": "getAssetsByOwner",
                    "params": {
                        "ownerAddress": address,
                        "page": 1,  # DAS pages are 1-based, not 0-based.
                        "limit": MAX_DAS_LIMIT,
                        "displayOptions": {
                            "showFungible": True,
                            "showNativeBalance": True,
                            "showZeroBalance": False,
                        },
                    },
                },
            )
            result = self._unwrap_rpc(payload)

            holdings: list[Holding] = []
            native = map_native_balance(result.get("nativeBalance"))
            if native is not None:
                holdings.append(native)

            items = result.get("items")
            if isinstance(items, list):
                for asset in items:
                    if not isinstance(asset, dict):
                        continue
                    holding = map_asset_to_holding(asset)
                    if holding is not None:
                        holdings.append(holding)

            # Largest USD value first; unpriced positions sink to the bottom
            # rather than being dropped, so the list stays complete.
            holdings.sort(key=lambda h: h.value_usd or Decimal(0), reverse=True)
            return holdings

        value, _ = await self.budget.cached(f"holdings:{address}", fetch)
        return value

    # ── Trades ──────────────────────────────────────────────────────────────
    async def get_wallet_trades(self, address: str, limit: int, cursor: str | None) -> TradePage:
        self._require_key()

        before_signature: str | None = None
        if cursor:
            try:
                _, before_signature = decode_cursor(cursor)
            except CursorError as exc:
                # Bad cursors are a client error, not a provider failure; surface
                # them so the router returns 422 instead of falling through.
                raise ValueError(str(exc)) from exc

        capped = max(1, min(limit, MAX_TX_LIMIT))

        async def fetch() -> TradePage:
            params: dict[str, Any] = {
                "api-key": self._api_key,
                "limit": capped,
                "type": "SWAP",
            }
            if before_signature:
                params["before-signature"] = before_signature

            payload = await self.budget.request_json(
                "addressTransactions",
                "GET",
                f"/v0/addresses/{address}/transactions",
                params=params,
            )
            if not isinstance(payload, list):
                raise UpstreamError("expected a JSON array of transactions", provider=self.name)

            trades: list[Trade] = []
            last_included: ClassifiedTrade | None = None
            for tx in payload:
                if not isinstance(tx, dict):
                    continue
                classified = parse_swap_transaction(tx, address)
                if not classified:
                    continue
                # Limit is applied at transaction granularity so a multi-leg swap
                # is never split across a page boundary — splitting it would drop
                # the remaining legs, since the next page resumes *after* this
                # signature.
                trades.extend(classified_to_trade(item) for item in classified)
                last_included = classified[-1]
                if len(trades) >= limit:
                    break

            trades.sort(key=lambda trade: (trade.block_time, trade.signature), reverse=True)

            # A short upstream page means we reached the end of history.
            has_more = len(payload) >= capped and last_included is not None
            next_cursor = (
                encode_cursor(last_included.block_time, last_included.signature)
                if has_more and last_included is not None
                else None
            )
            return TradePage(
                items=trades,
                page_info=PageInfo(next_cursor=next_cursor, has_more=has_more, limit=limit),
            )

        value, _ = await self.budget.cached(
            f"trades:{address}:{capped}:{before_signature or ''}", fetch
        )
        return value

    # ── Transport helpers ───────────────────────────────────────────────────
    def _unwrap_rpc(self, payload: Any) -> dict[str, Any]:
        """Unwrap a JSON-RPC 2.0 envelope.

        JSON-RPC signals application errors with HTTP 200 plus an ``error``
        member, so this check is what actually detects a failed DAS call.
        """
        if not isinstance(payload, dict):
            raise UpstreamError("expected a JSON-RPC object", provider=self.name)

        error = payload.get("error")
        if error:
            if isinstance(error, dict):
                code = error.get("code")
                message = error.get("message", "unknown RPC error")
                raise UpstreamError(f"RPC error {code}: {message}", provider=self.name)
            raise UpstreamError(f"RPC error: {error}", provider=self.name)

        result = payload.get("result")
        if not isinstance(result, dict):
            raise UpstreamError("RPC response had no result object", provider=self.name)
        return result
