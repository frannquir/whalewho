"""Wallet and holdings persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Token, Wallet, WalletHolding
from app.domain.amounts import raw_to_ui
from app.schemas.wallets import Holding


class WalletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Reads ───────────────────────────────────────────────────────────────
    async def get_by_address(self, address: str) -> Wallet | None:
        result = await self._session.execute(select(Wallet).where(Wallet.address == address))
        return result.scalar_one_or_none()

    async def list_holdings(self, wallet_id: int) -> list[Holding]:
        """Holdings joined to token metadata, largest USD value first.

        ``amount`` is recomputed from ``amount_raw`` and ``decimals`` on read —
        the scaled value is never stored, so there is no chance of the two
        drifting apart.
        """
        result = await self._session.execute(
            select(
                Token.mint,
                Token.symbol,
                Token.name,
                Token.decimals,
                Token.logo_uri,
                Token.price_usd,
                WalletHolding.amount_raw,
                WalletHolding.value_usd,
            )
            .join(Token, Token.id == WalletHolding.token_id)
            .where(WalletHolding.wallet_id == wallet_id)
            # NULLS LAST so unpriced positions sink instead of leading the list.
            .order_by(WalletHolding.value_usd.desc().nullslast(), Token.mint)
        )

        holdings: list[Holding] = []
        for row in result.all():
            decimals = row.decimals if row.decimals is not None else 0
            holdings.append(
                Holding(
                    mint=row.mint,
                    symbol=row.symbol,
                    name=row.name,
                    decimals=decimals,
                    logo_uri=row.logo_uri,
                    amount_raw=row.amount_raw,
                    amount=raw_to_ui(row.amount_raw, decimals),
                    price_usd=row.price_usd,
                    value_usd=row.value_usd,
                )
            )
        return holdings

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(Wallet))
        return int(result.scalar_one() or 0)

    # ── Writes ──────────────────────────────────────────────────────────────
    async def upsert(
        self,
        address: str,
        *,
        sol_balance_raw: Decimal | None = None,
        total_value_usd: Decimal | None = None,
        holdings_fetched_at: datetime | None = None,
        trades_fetched_at: datetime | None = None,
    ) -> int:
        """Upsert a wallet and return its id.

        Only the fields explicitly supplied are updated. Refreshing trades must
        not blank out ``holdings_fetched_at``, which is what a naive upsert of the
        whole row would do.
        """
        values: dict[str, Any] = {"address": address}
        for key, value in (
            ("sol_balance_raw", sol_balance_raw),
            ("total_value_usd", total_value_usd),
            ("holdings_fetched_at", holdings_fetched_at),
            ("trades_fetched_at", trades_fetched_at),
        ):
            if value is not None:
                values[key] = value

        statement = insert(Wallet).values(**values)
        updates = {key: statement.excluded[key] for key in values if key != "address"}
        if updates:
            statement = statement.on_conflict_do_update(
                index_elements=[Wallet.address], set_=updates
            )
        else:
            statement = statement.on_conflict_do_nothing(index_elements=[Wallet.address])

        result = await self._session.execute(statement.returning(Wallet.id))
        wallet_id = result.scalar_one_or_none()
        if wallet_id is not None:
            return int(wallet_id)

        # DO NOTHING matched an existing row and returned nothing; read the id.
        existing = await self._session.execute(
            select(Wallet.id).where(Wallet.address == address)
        )
        return int(existing.scalar_one())

    async def replace_holdings(
        self, wallet_id: int, rows: list[tuple[int, Decimal, Decimal | None]]
    ) -> int:
        """Upsert holdings and delete positions the wallet no longer has.

        A sold-out position must disappear, so this is a full replacement rather
        than a merge — but done as upsert-then-delete instead of delete-then-insert
        so a concurrent reader never observes an empty portfolio.
        """
        token_ids = [token_id for token_id, _, _ in rows]

        if rows:
            deduped: dict[int, dict[str, Any]] = {}
            for token_id, amount_raw, value_usd in rows:
                deduped[token_id] = {
                    "wallet_id": wallet_id,
                    "token_id": token_id,
                    "amount_raw": amount_raw,
                    "value_usd": value_usd,
                }
            statement = insert(WalletHolding).values(list(deduped.values()))
            statement = statement.on_conflict_do_update(
                index_elements=[WalletHolding.wallet_id, WalletHolding.token_id],
                set_={
                    "amount_raw": statement.excluded.amount_raw,
                    "value_usd": statement.excluded.value_usd,
                },
            )
            await self._session.execute(statement)

        stale = delete(WalletHolding).where(WalletHolding.wallet_id == wallet_id)
        if token_ids:
            stale = stale.where(WalletHolding.token_id.notin_(token_ids))
        await self._session.execute(stale)
        return len(rows)

    async def touch_holdings_fetched(self, wallet_id: int) -> None:
        wallet = await self._session.get(Wallet, wallet_id)
        if wallet is not None:
            wallet.holdings_fetched_at = datetime.now(UTC)
