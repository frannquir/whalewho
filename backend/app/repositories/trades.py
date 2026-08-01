"""Trade persistence and keyset pagination.

Pagination is a ``WHERE (block_time, signature) < (:time, :signature)`` row-value
comparison against the ``(wallet_id, block_time DESC)`` index. That is why there
is no OFFSET anywhere in this file: OFFSET makes page 100 scan 100 pages' worth of
rows, and it silently skips or repeats rows when new trades land mid-pagination.
``signature`` is the tiebreaker so trades sharing a ``block_time`` still have a
total order.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Token, Trade
from app.domain.amounts import lamports_to_sol, raw_to_ui
from app.domain.stats import TradeFact
from app.repositories.base import Repository
from app.schemas.wallets import Trade as TradeSchema


class TradeRepository(Repository):
    # ── Reads ───────────────────────────────────────────────────────────────
    def _base_query(self) -> Select[Any]:
        return select(
            Trade.signature,
            Trade.side,
            Trade.amount_raw,
            Trade.sol_amount_raw,
            Trade.usd_value,
            Trade.block_time,
            Token.mint,
            Token.symbol,
            Token.decimals,
        ).join(Token, Token.id == Trade.token_id)

    @staticmethod
    def _to_schema(row: Any) -> TradeSchema:
        decimals = row.decimals if row.decimals is not None else 0
        sol_raw = row.sol_amount_raw if row.sol_amount_raw is not None else Decimal(0)
        return TradeSchema(
            signature=row.signature,
            mint=row.mint,
            symbol=row.symbol,
            decimals=decimals,
            side=row.side,
            amount_raw=row.amount_raw,
            amount=raw_to_ui(row.amount_raw, decimals),
            sol_amount_raw=sol_raw,
            sol_amount=lamports_to_sol(sol_raw),
            usd_value=row.usd_value,
            block_time=row.block_time,
        )

    async def page_for_wallet(
        self,
        wallet_id: int,
        *,
        limit: int,
        after: tuple[datetime, str] | None = None,
    ) -> tuple[list[TradeSchema], bool]:
        return await self._page(Trade.wallet_id == wallet_id, limit=limit, after=after)

    async def page_for_token(
        self,
        token_id: int,
        *,
        limit: int,
        after: tuple[datetime, str] | None = None,
    ) -> tuple[list[TradeSchema], bool]:
        return await self._page(Trade.token_id == token_id, limit=limit, after=after)

    async def _page(
        self,
        predicate: Any,
        *,
        limit: int,
        after: tuple[datetime, str] | None,
    ) -> tuple[list[TradeSchema], bool]:
        """Return ``(rows, has_more)``.

        Fetches ``limit + 1`` rows: if the extra one materialises there is another
        page, which avoids a second COUNT query just to answer "is this the end?".
        """
        query = self._base_query().where(predicate)

        if after is not None:
            # The right-hand side is a plain tuple rather than a second `tuple_()`:
            # SQLAlchemy coerces each element against the corresponding column's
            # type, which is what binds `block_time` as TIMESTAMPTZ. `tuple_()`
            # there takes column expressions, not values.
            query = query.where(tuple_(Trade.block_time, Trade.signature) < after)

        query = query.order_by(Trade.block_time.desc(), Trade.signature.desc()).limit(limit + 1)

        result = await self.session.execute(query)
        rows = result.all()
        has_more = len(rows) > limit
        return [self._to_schema(row) for row in rows[:limit]], has_more

    async def facts_for_wallet(
        self, wallet_id: int, *, since: datetime | None = None, limit: int = 5000
    ) -> list[TradeFact]:
        """Minimal projection for statistics.

        Capped so a whale wallet cannot pull an unbounded result set into memory;
        the cap is reported by the service so the number is never silently partial.
        """
        query = (
            select(Trade.side, Trade.block_time, Trade.usd_value, Token.mint, Token.symbol)
            .join(Token, Token.id == Trade.token_id)
            .where(Trade.wallet_id == wallet_id)
        )
        if since is not None:
            query = query.where(Trade.block_time >= since)

        query = query.order_by(Trade.block_time.desc()).limit(limit)
        result = await self.session.execute(query)

        return [
            TradeFact(
                mint=row.mint,
                side=row.side,
                block_time=row.block_time,
                usd_value=row.usd_value,
                symbol=row.symbol,
            )
            for row in result.all()
        ]

    async def count(self) -> int:
        result = await self.session.execute(select(func.count()).select_from(Trade))
        return int(result.scalar_one() or 0)

    async def count_for_wallet(self, wallet_id: int) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Trade).where(Trade.wallet_id == wallet_id)
        )
        return int(result.scalar_one() or 0)

    # ── Writes ──────────────────────────────────────────────────────────────
    async def upsert_many(
        self, wallet_id: int, rows: list[dict[str, Any]]
    ) -> int:
        """Idempotently insert trades.

        Conflict target is the ``(signature, wallet_id, token_id)`` unique
        constraint, so re-ingesting an overlapping page — which happens on every
        refresh, since providers return the newest transactions each time — updates
        rather than duplicating.
        """
        if not rows:
            return 0

        deduped: dict[tuple[str, int], dict[str, Any]] = {}
        for row in rows:
            key = (row["signature"], row["token_id"])
            deduped[key] = {**row, "wallet_id": wallet_id}

        statement = insert(Trade).values(list(deduped.values()))
        statement = statement.on_conflict_do_update(
            constraint="uq_trades_signature_leg",
            set_={
                "side": statement.excluded.side,
                "amount_raw": statement.excluded.amount_raw,
                "sol_amount_raw": statement.excluded.sol_amount_raw,
                "usd_value": func.coalesce(
                    statement.excluded.usd_value, Trade.usd_value
                ),
                "block_time": statement.excluded.block_time,
            },
        )
        await self.session.execute(statement)
        return len(deduped)
