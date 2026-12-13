from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Market = Literal["IN", "US"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)
    default_market: Market = "US"


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORM):
    id: int
    email: str
    display_name: str
    default_market: str
    preferences: dict
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RiskThresholds(BaseModel):
    var_95_1d: float = Field(0.03, gt=0, lt=1, description="Alert when 1-day 95% historical VaR exceeds this loss fraction")
    max_drawdown: float = Field(0.20, gt=0, lt=1)
    annualized_volatility: float = Field(0.35, gt=0, lt=5)
    max_position_weight: float = Field(0.40, gt=0, le=1)


class UserUpdateIn(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=120)
    default_market: Market | None = None
    risk_thresholds: RiskThresholds | None = None


# ---------- instruments ----------
class InstrumentOut(ORM):
    id: int
    symbol: str
    company_name: str
    exchange: str
    country: str
    currency: str
    asset_type: str
    sector: str | None
    provider: str
    provider_symbol: str
    is_active: bool
    is_benchmark: bool


class InstrumentCreateIn(BaseModel):
    provider_symbol: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9\.\-\^&=]+$")
    company_name: str = Field(min_length=1, max_length=200)
    exchange: Literal["NSE", "BSE", "NYSE", "NASDAQ"]
    asset_type: Literal["equity", "etf"] = "equity"


# ---------- watchlists ----------
class WatchlistCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WatchlistItemIn(BaseModel):
    instrument_id: int


# ---------- strategies ----------
class StrategyConfigIn(BaseModel):
    params: dict[str, float | int] = Field(default_factory=dict)
    sizing_method: Literal["equal_weight", "fixed_fraction"] = "equal_weight"
    position_fraction: float | None = 1.0
    max_exposure: float | None = 1.0
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    rebalance: Literal["on_signal"] = "on_signal"


class StrategyCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    strategy_type: str
    description: str | None = Field(None, max_length=2000)
    config: StrategyConfigIn = Field(default_factory=StrategyConfigIn)


class StrategyUpdateIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=2000)
    config: StrategyConfigIn | None = None


class StrategyOut(ORM):
    id: int
    name: str
    strategy_type: str
    description: str | None
    config: dict
    version: int
    created_at: datetime
    updated_at: datetime


class StrategyVersionOut(ORM):
    id: int
    version: int
    strategy_type: str
    config: dict
    created_at: datetime


# ---------- backtests ----------
class BacktestRunIn(BaseModel):
    strategy_id: int
    instrument_ids: list[int] = Field(min_length=1, max_length=10)
    start_date: date
    end_date: date
    initial_capital: float = Field(gt=0, le=1e12)
    currency: Literal["INR", "USD"] | None = None
    benchmark_instrument_id: int | None = None
    fee_bps: float = Field(5.0, ge=0, le=500)
    min_fee: float = Field(0.0, ge=0, le=10000)
    slippage_bps: float = Field(5.0, ge=0, le=500)
    rf_annual: float = Field(0.0, ge=-0.05, le=0.5)
    name: str | None = Field(None, max_length=200)


class BacktestRunOut(ORM):
    id: int
    name: str
    status: str
    strategy_id: int | None
    strategy_version_id: int | None
    job_id: int | None
    start_date: date
    end_date: date
    initial_capital: Decimal
    currency: str
    instrument_ids: list
    benchmark_instrument_id: int | None
    config: dict
    assumptions: dict | None
    metrics: dict | None
    benchmark_metrics: dict | None
    data_reference: dict | None
    engine_version: str | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class BacktestTradeOut(ORM):
    id: int
    instrument_id: int
    side: str
    signal_date: date
    executed_date: date
    reference_price: Decimal
    execution_price: Decimal
    quantity: Decimal
    notional: Decimal
    fees: Decimal
    slippage_cost: Decimal
    realized_pnl: Decimal | None
    cash_after: Decimal
    position_after: Decimal
    reason: str | None


class JobOut(ORM):
    id: int
    kind: str
    status: str
    progress: float
    message: str | None
    error: str | None
    entity_type: str | None
    entity_id: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class Accepted(BaseModel):
    job_id: int
    entity_id: int
    status: str
    detail: dict[str, Any] | None = None


def _upper(v: str) -> str:
    return v.upper().strip()


class SymbolField(BaseModel):
    symbol: str

    @field_validator("symbol")
    @classmethod
    def _u(cls, v: str) -> str:
        return _upper(v)
