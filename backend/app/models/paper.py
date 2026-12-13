"""Paper-trading persistence.

Accounting model: ``paper_ledger_entries`` is an append-only cash ledger and ``paper_trades`` an append-only
fill log. ``PaperAccount.cash_balance`` and ``PaperPosition`` rows are caches that must always reconcile to
those logs for the account's current ``epoch`` (an epoch begins at account creation and at every reset).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Money, Price, Qty, UTCDateTime, utcnow


class PaperAccount(Base):
    __tablename__ = "paper_accounts"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_paper_accounts_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    base_currency: Mapped[str] = mapped_column(String(3))
    initial_capital: Mapped[Decimal] = mapped_column(Money)
    cash_balance: Mapped[Decimal] = mapped_column(Money)  # cache of SUM(ledger.amount) for current epoch
    fee_bps: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    min_fee: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    slippage_bps: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    epoch: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_reset_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class PaperOrder(Base):
    __tablename__ = "paper_orders"
    __table_args__ = (
        UniqueConstraint("paper_account_id", "idempotency_key", name="uq_paper_orders_account_idem"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    epoch: Mapped[int] = mapped_column(Integer)
    order_type: Mapped[str] = mapped_column(String(8))  # MARKET | LIMIT
    side: Mapped[str] = mapped_column(String(4))  # BUY | SELL
    quantity: Mapped[Decimal] = mapped_column(Qty)
    limit_price: Mapped[Decimal | None] = mapped_column(Price, nullable=True)
    status: Mapped[str] = mapped_column(String(12), index=True)  # PENDING | FILLED | REJECTED | CANCELLED
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reserved_cash: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class PaperTrade(Base):
    """A simulated fill. One order fills at most once (unique order id → no duplicate fills)."""

    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_order_id: Mapped[int] = mapped_column(ForeignKey("paper_orders.id", ondelete="CASCADE"), unique=True)
    paper_account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    epoch: Mapped[int] = mapped_column(Integer)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[Decimal] = mapped_column(Qty)
    reference_price: Mapped[Decimal] = mapped_column(Price)
    execution_price: Mapped[Decimal] = mapped_column(Price)
    notional: Mapped[Decimal] = mapped_column(Money)
    fees: Mapped[Decimal] = mapped_column(Money)
    slippage: Mapped[Decimal] = mapped_column(Money)
    realized_pnl: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    price_source: Mapped[str] = mapped_column(String(80))
    price_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PaperLedgerEntry(Base):
    """Append-only cash ledger. ``amount`` is signed in account currency."""

    __tablename__ = "paper_ledger_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    epoch: Mapped[int] = mapped_column(Integer)
    entry_type: Mapped[str] = mapped_column(String(16))  # DEPOSIT | BUY | SELL | FEE
    amount: Mapped[Decimal] = mapped_column(Money)
    balance_after: Mapped[Decimal] = mapped_column(Money)
    paper_trade_id: Mapped[int | None] = mapped_column(ForeignKey("paper_trades.id"), nullable=True)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    __table_args__ = (UniqueConstraint("paper_account_id", "instrument_id", name="uq_paper_positions_acct_instr"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    quantity: Mapped[Decimal] = mapped_column(Qty)
    average_cost: Mapped[Decimal] = mapped_column(Price)  # includes buy-side fees per share
    realized_pnl: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


__all__ = ["PaperAccount", "PaperLedgerEntry", "PaperOrder", "PaperPosition", "PaperTrade", "Text"]
