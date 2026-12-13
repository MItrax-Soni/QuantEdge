from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Price, UTCDateTime, utcnow


class Instrument(Base):
    """Canonical instrument master. ``provider_symbol`` maps to the provider's ticker (e.g. RELIANCE.NS)."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("exchange", "symbol", name="uq_instruments_exchange_symbol"),
        UniqueConstraint("provider", "provider_symbol", name="uq_instruments_provider_symbol"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    company_name: Mapped[str] = mapped_column(String(200), index=True)
    exchange: Mapped[str] = mapped_column(String(16))  # NSE | BSE | NYSE | NASDAQ
    country: Mapped[str] = mapped_column(String(2))  # IN | US
    currency: Mapped[str] = mapped_column(String(3))  # INR | USD
    asset_type: Mapped[str] = mapped_column(String(16), default="equity")  # equity | index | etf
    sector: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), default="yfinance")
    provider_symbol: Mapped[str] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_benchmark: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MarketBar(Base):
    """OHLCV bar. Prices are *unadjusted* as traded; ``adj_close`` carries the provider's split+dividend
    adjusted close so an adjustment factor (adj_close / close) can be derived consistently."""

    __tablename__ = "market_bars"
    __table_args__ = (
        UniqueConstraint("instrument_id", "interval", "ts", name="uq_market_bars_instrument_interval_ts"),
        Index("ix_market_bars_instrument_interval_ts", "instrument_id", "interval", "ts"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    interval: Mapped[str] = mapped_column(String(8), default="1d")
    ts: Mapped[datetime] = mapped_column(UTCDateTime)  # UTC instant of the bar start (session open for daily)
    session_date: Mapped[date] = mapped_column(Date)  # exchange-local trading date
    open: Mapped[Decimal] = mapped_column(Price)
    high: Mapped[Decimal] = mapped_column(Price)
    low: Mapped[Decimal] = mapped_column(Price)
    close: Mapped[Decimal] = mapped_column(Price)
    adj_close: Mapped[Decimal | None] = mapped_column(Price, nullable=True)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)
    provider: Mapped[str] = mapped_column(String(32))
    adjustment_status: Mapped[str] = mapped_column(String(32), default="unadjusted_with_adj_close")
    quality_flags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DataFetchLog(Base):
    """Provenance record of every ingestion attempt."""

    __tablename__ = "data_fetch_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id", ondelete="SET NULL"), nullable=True, index=True)
    provider: Mapped[str] = mapped_column(String(32))
    interval: Mapped[str] = mapped_column(String(8))
    requested_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    requested_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # ok | partial | error
    rows_received: Mapped[int] = mapped_column(Integer, default=0)
    rows_upserted: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    quality_issues: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_last_bar_ts: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class ProviderHealth(Base):
    __tablename__ = "provider_health"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="unknown")  # ok | degraded | down | disabled | unknown
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
