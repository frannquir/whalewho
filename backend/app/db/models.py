"""SQLAlchemy 2.0 models.

Slim by design: Postgres is a cache in front of the providers, not a warehouse.
Nothing here is the system of record — every table can be dropped and rebuilt
from a provider call.

Two conventions are enforced by the column types themselves:

* **Amounts are ``NUMERIC``, never float, and stored in raw base units** next to
  the token's ``decimals``. ``NUMERIC(38, 0)`` holds any u64 balance (max ~1.8e19)
  with room to spare, and scale 0 makes "this is an integer count of base units"
  a database-level guarantee rather than a convention.
* **Timestamps are ``TIMESTAMPTZ``**, always written as UTC-aware datetimes.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# Raw base units: an integer count, wide enough for any u64 supply.
RawAmount = Numeric(38, 0)
# USD money: two decimal places.
UsdAmount = Numeric(20, 2)
# Prices: eight decimal places, enough for sub-micro-cent memecoins.
PriceAmount = Numeric(20, 8)
# Percentages: NUMERIC(10, 4), e.g. -2.5600.
PercentAmount = Numeric(10, 4)

TZDateTime = DateTime(timezone=True)


class Token(Base):
    """A token we have seen. ``mint`` is the natural key; ``id`` is a surrogate."""

    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    symbol: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(256))
    # Nullable because DexScreener does not report decimals; upserts must not
    # overwrite a known value with NULL (see TokenRepository.upsert_many).
    decimals: Mapped[int | None] = mapped_column(SmallInteger)
    logo_uri: Mapped[str | None] = mapped_column(Text)

    price_usd: Mapped[Decimal | None] = mapped_column(PriceAmount)
    market_cap_usd: Mapped[Decimal | None] = mapped_column(UsdAmount)
    volume_24h_usd: Mapped[Decimal | None] = mapped_column(UsdAmount)
    price_change_24h: Mapped[Decimal | None] = mapped_column(PercentAmount)

    fetched_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=func.now()
    )

    holdings: Mapped[list[WalletHolding]] = relationship(
        back_populates="token", cascade="all, delete-orphan"
    )


class Wallet(Base):
    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    address: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    sol_balance_raw: Mapped[Decimal | None] = mapped_column(RawAmount)
    total_value_usd: Mapped[Decimal | None] = mapped_column(UsdAmount)

    # Tracked separately: holdings and trades are refreshed on different TTLs and
    # by different providers, so one being stale must not invalidate the other.
    holdings_fetched_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    trades_fetched_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=func.now()
    )

    holdings: Mapped[list[WalletHolding]] = relationship(
        back_populates="wallet", cascade="all, delete-orphan"
    )


class WalletHolding(Base):
    """Current position. Composite PK — one row per (wallet, token), no history."""

    __tablename__ = "wallet_holdings"

    wallet_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("wallets.id", ondelete="CASCADE"), primary_key=True
    )
    token_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tokens.id", ondelete="CASCADE"), primary_key=True
    )
    amount_raw: Mapped[Decimal] = mapped_column(RawAmount, nullable=False)
    value_usd: Mapped[Decimal | None] = mapped_column(UsdAmount)

    wallet: Mapped[Wallet] = relationship(back_populates="holdings")
    token: Mapped[Token] = relationship(back_populates="holdings")


class Trade(Base):
    """One classified swap leg.

    The unique constraint is on ``(signature, wallet_id, token_id)`` rather than
    ``signature`` alone because a single transaction can trade several tokens,
    and each leg is its own row.
    """

    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    wallet_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    token_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tokens.id", ondelete="CASCADE"), nullable=False
    )
    side: Mapped[str] = mapped_column(Text, nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(RawAmount, nullable=False)
    sol_amount_raw: Mapped[Decimal | None] = mapped_column(RawAmount)
    usd_value: Mapped[Decimal | None] = mapped_column(UsdAmount)
    block_time: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)

    __table_args__ = (
        CheckConstraint("side IN ('buy', 'sell')", name="ck_trades_side"),
        UniqueConstraint("signature", "wallet_id", "token_id", name="uq_trades_signature_leg"),
        # Descending on block_time to match the only sort order we serve, so
        # keyset pagination is an index scan with no sort step.
        Index("ix_trades_wallet_block_time", "wallet_id", block_time.desc()),
        Index("ix_trades_token_block_time", "token_id", block_time.desc()),
    )


class Candle(Base):
    """OHLCV bar. Composite PK makes re-ingesting the same window idempotent."""

    __tablename__ = "candles"

    token_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tokens.id", ondelete="CASCADE"), primary_key=True
    )
    interval: Mapped[str] = mapped_column(Text, primary_key=True)
    ts: Mapped[datetime] = mapped_column(TZDateTime, primary_key=True)

    o: Mapped[Decimal] = mapped_column(PriceAmount, nullable=False)
    h: Mapped[Decimal] = mapped_column(PriceAmount, nullable=False)
    l: Mapped[Decimal] = mapped_column(PriceAmount, nullable=False)  # noqa: E741
    c: Mapped[Decimal] = mapped_column(PriceAmount, nullable=False)
    volume_usd: Mapped[Decimal | None] = mapped_column(UsdAmount)
