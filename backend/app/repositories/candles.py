"""Candle persistence.

The composite primary key ``(token_id, interval, ts)`` makes re-ingestion free:
the in-progress bar gets rewritten on every refresh with its latest values, and
already-closed bars are simply overwritten with identical data.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Candle as CandleRow
from app.schemas.tokens import Candle, Interval


class CandleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_recent(
        self, token_id: int, interval: Interval, limit: int
    ) -> list[Candle]:
        """The ``limit`` most recent bars, returned oldest-first for plotting.

        Selected DESC so the index can stop early, then reversed in Python — much
        cheaper than an ASC scan over the whole series.
        """
        result = await self._session.execute(
            select(CandleRow)
            .where(CandleRow.token_id == token_id, CandleRow.interval == interval.value)
            .order_by(CandleRow.ts.desc())
            .limit(limit)
        )
        rows = list(result.scalars())
        rows.reverse()
        return [
            Candle(
                ts=row.ts,
                interval=interval,
                open=row.o,
                high=row.h,
                low=row.l,
                close=row.c,
                volume_usd=row.volume_usd,
            )
            for row in rows
        ]

    async def latest_ts(self, token_id: int, interval: Interval) -> datetime | None:
        result = await self._session.execute(
            select(func.max(CandleRow.ts)).where(
                CandleRow.token_id == token_id, CandleRow.interval == interval.value
            )
        )
        return result.scalar_one_or_none()

    async def upsert_many(
        self, token_id: int, interval: Interval, candles: list[Candle]
    ) -> int:
        if not candles:
            return 0

        deduped: dict[datetime, dict[str, object]] = {}
        for candle in candles:
            deduped[candle.ts] = {
                "token_id": token_id,
                "interval": interval.value,
                "ts": candle.ts,
                "o": candle.open,
                "h": candle.high,
                "l": candle.low,
                "c": candle.close,
                "volume_usd": candle.volume_usd,
            }

        statement = insert(CandleRow).values(list(deduped.values()))
        statement = statement.on_conflict_do_update(
            index_elements=[CandleRow.token_id, CandleRow.interval, CandleRow.ts],
            set_={
                "o": statement.excluded.o,
                "h": statement.excluded.h,
                "l": statement.excluded.l,
                "c": statement.excluded.c,
                "volume_usd": statement.excluded.volume_usd,
            },
        )
        await self._session.execute(statement)
        return len(deduped)

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(CandleRow))
        return int(result.scalar_one() or 0)
