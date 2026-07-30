"""initial schema

Creates the five cache tables: tokens, wallets, wallet_holdings, trades, candles.

Three details here are load-bearing rather than incidental, and autogenerate will
report drift if any of them is changed in only one of the two places:

* **Every amount is NUMERIC with an explicit precision and scale.** ``NUMERIC(38, 0)``
  holds any u64 raw balance, and scale 0 makes "this is an integer count of base
  units" a database-level guarantee. USD is ``(20, 2)``, prices are ``(20, 8)``,
  percentages are ``(10, 4)``. No amount column is ever a float.
* **Every timestamp is TIMESTAMPTZ.** A naive ``TIMESTAMP`` here would silently
  reinterpret UTC block times in the server's local zone.
* **The two trades indexes are descending on ``block_time``.** That is the only
  order the API serves, so keyset pagination becomes a plain index scan with no
  sort step. A default ascending index would still be *used*, just with a sort on
  top of it, which is exactly the cost the keyset design exists to avoid.

Revision ID: a044e6275882
Revises:
Create Date: 2026-07-30 14:17:55.518671+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a044e6275882"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tokens",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("mint", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=256), nullable=True),
        # Nullable: DexScreener does not report decimals, and an upsert from it
        # must not overwrite a value another provider already gave us.
        sa.Column("decimals", sa.SmallInteger(), nullable=True),
        sa.Column("logo_uri", sa.Text(), nullable=True),
        sa.Column("price_usd", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("market_cap_usd", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("volume_24h_usd", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("price_change_24h", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tokens_mint"), "tokens", ["mint"], unique=True)

    op.create_table(
        "wallets",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("address", sa.String(length=64), nullable=False),
        sa.Column("sol_balance_raw", sa.Numeric(precision=38, scale=0), nullable=True),
        sa.Column("total_value_usd", sa.Numeric(precision=20, scale=2), nullable=True),
        # Two fetch stamps, not one: holdings and trades refresh on different TTLs
        # from different providers, so one going stale must not invalidate the other.
        sa.Column("holdings_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trades_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_wallets_address"), "wallets", ["address"], unique=True)

    op.create_table(
        "candles",
        sa.Column("token_id", sa.BigInteger(), nullable=False),
        sa.Column("interval", sa.Text(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("o", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("h", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("l", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("c", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("volume_usd", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.ForeignKeyConstraint(["token_id"], ["tokens.id"], ondelete="CASCADE"),
        # Composite PK, so re-ingesting a window rewrites bars instead of duplicating
        # them — the in-progress bar is overwritten on every refresh.
        sa.PrimaryKeyConstraint("token_id", "interval", "ts"),
    )

    op.create_table(
        "trades",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("signature", sa.String(length=128), nullable=False),
        sa.Column("wallet_id", sa.BigInteger(), nullable=False),
        sa.Column("token_id", sa.BigInteger(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("amount_raw", sa.Numeric(precision=38, scale=0), nullable=False),
        sa.Column("sol_amount_raw", sa.Numeric(precision=38, scale=0), nullable=True),
        sa.Column("usd_value", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("block_time", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_trades_side"),
        sa.ForeignKeyConstraint(["token_id"], ["tokens.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["wallet_id"], ["wallets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        # One transaction can trade several tokens and each leg is its own row, so
        # the conflict target is the leg, not the signature.
        sa.UniqueConstraint(
            "signature", "wallet_id", "token_id", name="uq_trades_signature_leg"
        ),
    )
    op.create_index(
        "ix_trades_token_block_time",
        "trades",
        ["token_id", sa.literal_column("block_time DESC")],
        unique=False,
    )
    op.create_index(
        "ix_trades_wallet_block_time",
        "trades",
        ["wallet_id", sa.literal_column("block_time DESC")],
        unique=False,
    )

    op.create_table(
        "wallet_holdings",
        sa.Column("wallet_id", sa.BigInteger(), nullable=False),
        sa.Column("token_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_raw", sa.Numeric(precision=38, scale=0), nullable=False),
        sa.Column("value_usd", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.ForeignKeyConstraint(["token_id"], ["tokens.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["wallet_id"], ["wallets.id"], ondelete="CASCADE"),
        # Current position only, no history: one row per (wallet, token).
        sa.PrimaryKeyConstraint("wallet_id", "token_id"),
    )


def downgrade() -> None:
    # Children before parents; the CASCADE foreign keys point at tokens/wallets.
    op.drop_table("wallet_holdings")
    op.drop_index("ix_trades_wallet_block_time", table_name="trades")
    op.drop_index("ix_trades_token_block_time", table_name="trades")
    op.drop_table("trades")
    op.drop_table("candles")
    op.drop_index(op.f("ix_wallets_address"), table_name="wallets")
    op.drop_table("wallets")
    op.drop_index(op.f("ix_tokens_mint"), table_name="tokens")
    op.drop_table("tokens")
