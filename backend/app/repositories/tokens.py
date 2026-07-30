"""Token persistence. The only module that writes SQL for ``tokens``.

Every write is an idempotent ``INSERT ... ON CONFLICT DO UPDATE``, so replaying a
provider response is a no-op rather than a duplicate-key error. That matters here
because two concurrent requests for the same mint will both try to write it.

The COALESCE in each update clause is load-bearing: providers cover different
fields (DexScreener has no ``decimals``, Birdeye has no pair metadata), and a
plain assignment would let whichever provider answered last erase what the other
one knew. ``COALESCE(excluded.col, tokens.col)`` means "update when we learned
something, otherwise keep what we had".
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Token
from app.schemas.tokens import TokenOverview, TokenSummary

# Fields that should survive a provider that does not report them.
_PRESERVE_IF_NULL = (
    "symbol",
    "name",
    "decimals",
    "logo_uri",
    "price_usd",
    "market_cap_usd",
    "volume_24h_usd",
    "price_change_24h",
)


def _row_from_summary(summary: TokenSummary, fetched_at: datetime) -> dict[str, Any]:
    return {
        "mint": summary.mint,
        "symbol": summary.symbol,
        "name": summary.name,
        "decimals": summary.decimals,
        "logo_uri": summary.logo_uri,
        "price_usd": summary.price_usd,
        "market_cap_usd": summary.market_cap_usd,
        "volume_24h_usd": summary.volume_24h_usd,
        "price_change_24h": summary.price_change_24h,
        "fetched_at": fetched_at,
    }


class TokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Reads ───────────────────────────────────────────────────────────────
    async def get_by_mint(self, mint: str) -> Token | None:
        result = await self._session.execute(select(Token).where(Token.mint == mint))
        return result.scalar_one_or_none()

    async def get_by_mints(self, mints: list[str]) -> dict[str, Token]:
        if not mints:
            return {}
        result = await self._session.execute(select(Token).where(Token.mint.in_(mints)))
        return {token.mint: token for token in result.scalars()}

    async def ids_for_mints(self, mints: list[str]) -> dict[str, int]:
        if not mints:
            return {}
        result = await self._session.execute(
            select(Token.mint, Token.id).where(Token.mint.in_(mints))
        )
        return {mint: token_id for mint, token_id in result.all()}

    async def list_by_mints_ordered(self, mints: list[str]) -> list[Token]:
        """Fetch tokens and return them in the order the mints were given."""
        by_mint = await self.get_by_mints(mints)
        return [by_mint[mint] for mint in mints if mint in by_mint]

    # ── Writes ──────────────────────────────────────────────────────────────
    async def upsert(
        self, summary: TokenSummary, *, fetched_at: datetime | None = None
    ) -> int | None:
        """Upsert one token, returning its surrogate id."""
        ids = await self.upsert_many([summary], fetched_at=fetched_at)
        return ids.get(summary.mint)

    async def upsert_many(
        self, summaries: list[TokenSummary], *, fetched_at: datetime | None = None
    ) -> dict[str, int]:
        """Upsert a batch, returning ``{mint: token_id}``.

        One statement for the whole batch: a trending refresh writes 20 tokens in
        a single round trip instead of 20.
        """
        if not summaries:
            return {}

        stamp = fetched_at or datetime.now(UTC)

        # Deduplicate by mint — Postgres rejects a statement that hits the same
        # conflict target twice ("ON CONFLICT DO UPDATE command cannot affect row
        # a second time"). Later entries win, as they are the fresher read.
        deduped: dict[str, dict[str, Any]] = {}
        for summary in summaries:
            deduped[summary.mint] = _row_from_summary(summary, stamp)

        statement = insert(Token).values(list(deduped.values()))
        statement = statement.on_conflict_do_update(
            index_elements=[Token.mint],
            set_={
                name: func.coalesce(
                    statement.excluded[name], getattr(Token, name)
                )
                for name in _PRESERVE_IF_NULL
            }
            | {"fetched_at": statement.excluded.fetched_at},
        ).returning(Token.mint, Token.id)

        result = await self._session.execute(statement)
        return {mint: token_id for mint, token_id in result.all()}

    async def ensure_mints(self, mints: list[str]) -> dict[str, int]:
        """Make sure a row exists for each mint, without touching market data.

        Needed before writing trades or holdings: a wallet can hold a token we
        have never priced, and the foreign key still has to resolve. ``DO NOTHING``
        on conflict, so this never clobbers a populated row.
        """
        unique = sorted({mint for mint in mints if mint})
        if not unique:
            return {}

        statement = (
            insert(Token)
            .values([{"mint": mint} for mint in unique])
            .on_conflict_do_nothing(index_elements=[Token.mint])
        )
        await self._session.execute(statement)
        # DO NOTHING returns no row for existing mints, so re-read to get every id.
        return await self.ids_for_mints(unique)

    async def ensure_from_holdings(
        self, entries: list[tuple[str, int | None, str | None, str | None, str | None]]
    ) -> dict[str, int]:
        """Ensure rows exist for ``(mint, decimals, symbol, name, logo_uri)`` tuples.

        Holdings and trades carry authoritative ``decimals`` from the chain, which
        is often the only place we can learn it.
        """
        if not entries:
            return {}

        deduped: dict[str, dict[str, Any]] = {}
        for mint, decimals, symbol, name, logo_uri in entries:
            if not mint:
                continue
            deduped[mint] = {
                "mint": mint,
                "decimals": decimals,
                "symbol": symbol,
                "name": name,
                "logo_uri": logo_uri,
            }
        if not deduped:
            return {}

        statement = insert(Token).values(list(deduped.values()))
        statement = statement.on_conflict_do_update(
            index_elements=[Token.mint],
            set_={
                name: func.coalesce(statement.excluded[name], getattr(Token, name))
                for name in ("decimals", "symbol", "name", "logo_uri")
            },
        ).returning(Token.mint, Token.id)

        result = await self._session.execute(statement)
        return {mint: token_id for mint, token_id in result.all()}

    # ── Aggregates for /stats/overview ──────────────────────────────────────
    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(Token))
        return int(result.scalar_one() or 0)

    async def market_totals(self) -> tuple[Decimal, Decimal, int]:
        """``(sum(market_cap), sum(volume_24h), tokens_with_a_price)``."""
        result = await self._session.execute(
            select(
                func.coalesce(func.sum(Token.market_cap_usd), 0),
                func.coalesce(func.sum(Token.volume_24h_usd), 0),
                func.count(Token.price_usd),
            )
        )
        market_cap, volume, priced = result.one()
        return Decimal(market_cap), Decimal(volume), int(priced or 0)

    async def most_recent_fetch(self) -> datetime | None:
        result = await self._session.execute(select(func.max(Token.fetched_at)))
        return result.scalar_one_or_none()

    @staticmethod
    def to_summary(token: Token) -> TokenSummary:
        return TokenSummary(
            mint=token.mint,
            symbol=token.symbol,
            name=token.name,
            decimals=token.decimals,
            logo_uri=token.logo_uri,
            price_usd=token.price_usd,
            price_change_24h=token.price_change_24h,
            volume_24h_usd=token.volume_24h_usd,
            market_cap_usd=token.market_cap_usd,
        )

    @staticmethod
    def to_overview(token: Token) -> TokenOverview:
        return TokenOverview(
            mint=token.mint,
            symbol=token.symbol,
            name=token.name,
            decimals=token.decimals,
            logo_uri=token.logo_uri,
            price_usd=token.price_usd,
            price_change_24h=token.price_change_24h,
            volume_24h_usd=token.volume_24h_usd,
            market_cap_usd=token.market_cap_usd,
        )
