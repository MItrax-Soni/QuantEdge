from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, Paging
from app.models import Instrument, PaperAccount, PaperLedgerEntry, PaperOrder, PaperTrade
from app.paper_trading import service as paper

router = APIRouter(prefix="/paper", tags=["paper"])

SIM_NOTICE = "SIMULATION ONLY — virtual capital; no orders are sent to any broker or exchange."


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_currency: Literal["INR", "USD"]
    initial_capital: float = Field(gt=0, le=1e11)
    fee_bps: float = Field(5.0, ge=0, le=200)
    min_fee: float = Field(0.0, ge=0, le=1000)
    slippage_bps: float = Field(5.0, ge=0, le=200)


class OrderIn(BaseModel):
    account_id: int
    instrument_id: int
    side: Literal["BUY", "SELL"]
    order_type: Literal["MARKET", "LIMIT"] = "MARKET"
    quantity: float = Field(gt=0, le=1e9)
    limit_price: float | None = Field(None, gt=0)
    idempotency_key: str | None = Field(None, max_length=64)


class ResetIn(BaseModel):
    confirm_name: str


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    paper_account_id: int
    instrument_id: int
    order_type: str
    side: str
    quantity: Decimal
    limit_price: Decimal | None
    status: str
    reject_reason: str | None
    status_note: str | None
    reserved_cash: Decimal
    created_at: datetime
    updated_at: datetime


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    paper_order_id: int
    instrument_id: int
    side: str
    quantity: Decimal
    reference_price: Decimal
    execution_price: Decimal
    notional: Decimal
    fees: Decimal
    slippage: Decimal
    realized_pnl: Decimal | None
    price_source: str
    price_timestamp: datetime | None
    executed_at: datetime


class LedgerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    epoch: int
    entry_type: str
    amount: Decimal
    balance_after: Decimal
    paper_trade_id: int | None
    description: str | None
    created_at: datetime


def _summary(db, acct: PaperAccount) -> dict:
    return paper.account_summary(db, acct) | {"notice": SIM_NOTICE}


@router.get("/accounts")
def list_accounts(user: CurrentUser, db: DB) -> list[dict]:
    accts = db.execute(select(PaperAccount).where(PaperAccount.user_id == user.id).order_by(PaperAccount.created_at)).scalars()
    return [_summary(db, a) for a in accts]


@router.post("/accounts", status_code=201)
def create_account(body: AccountIn, user: CurrentUser, db: DB) -> dict:
    acct = paper.create_account(db, user.id, body.name.strip(), body.base_currency, body.initial_capital, body.fee_bps, body.min_fee, body.slippage_bps)
    return _summary(db, acct)


@router.get("/accounts/{account_id}")
def get_account(account_id: int, user: CurrentUser, db: DB) -> dict:
    acct = paper.get_account(db, user.id, account_id)
    paper.process_pending(db, acct)
    return _summary(db, acct)


@router.post("/accounts/{account_id}/process")
def process_account(account_id: int, user: CurrentUser, db: DB) -> dict:
    acct = paper.get_account(db, user.id, account_id, lock=True)
    n = paper.process_pending(db, acct)
    return {"filled": n, "account": _summary(db, acct)}


@router.post("/accounts/{account_id}/reset")
def reset_account(account_id: int, body: ResetIn, user: CurrentUser, db: DB) -> dict:
    acct = paper.reset_account(db, user.id, account_id, body.confirm_name)
    return _summary(db, acct)


@router.get("/accounts/{account_id}/ledger", response_model=list[LedgerOut])
def ledger(account_id: int, user: CurrentUser, db: DB, page: Paging, all_epochs: bool = False) -> list[PaperLedgerEntry]:
    acct = paper.get_account(db, user.id, account_id)
    stmt = select(PaperLedgerEntry).where(PaperLedgerEntry.paper_account_id == acct.id)
    if not all_epochs:
        stmt = stmt.where(PaperLedgerEntry.epoch == acct.epoch)
    return list(db.execute(stmt.order_by(PaperLedgerEntry.id.desc()).limit(page.limit).offset(page.offset)).scalars())


@router.get("/accounts/{account_id}/reconcile")
def reconcile(account_id: int, user: CurrentUser, db: DB) -> dict:
    return paper.reconcile(db, paper.get_account(db, user.id, account_id))


@router.post("/orders", response_model=OrderOut, status_code=201)
def submit_order(body: OrderIn, user: CurrentUser, db: DB) -> PaperOrder:
    return paper.submit_order(db, user.id, body.account_id, body.instrument_id, body.side, body.order_type, body.quantity, body.limit_price,
                              body.idempotency_key)


@router.delete("/orders/{order_id}", response_model=OrderOut)
def cancel_order(order_id: int, user: CurrentUser, db: DB) -> PaperOrder:
    return paper.cancel_order(db, user.id, order_id)


@router.get("/orders", response_model=list[OrderOut])
def list_orders(user: CurrentUser, db: DB, page: Paging, account_id: int = Query(...),
                status: Literal["PENDING", "FILLED", "REJECTED", "CANCELLED"] | None = None) -> list[PaperOrder]:
    acct = paper.get_account(db, user.id, account_id)
    stmt = select(PaperOrder).where(PaperOrder.paper_account_id == acct.id, PaperOrder.epoch == acct.epoch)
    if status:
        stmt = stmt.where(PaperOrder.status == status)
    return list(db.execute(stmt.order_by(PaperOrder.created_at.desc(), PaperOrder.id.desc()).limit(page.limit).offset(page.offset)).scalars())


@router.get("/positions")
def list_positions(user: CurrentUser, db: DB, account_id: int = Query(...)) -> list[dict]:
    acct = paper.get_account(db, user.id, account_id)
    return [p for p in paper.positions_view(db, acct) if Decimal(p["quantity"]) != 0]


@router.get("/trades", response_model=list[TradeOut])
def list_trades(user: CurrentUser, db: DB, page: Paging, account_id: int = Query(...)) -> list[PaperTrade]:
    acct = paper.get_account(db, user.id, account_id)
    return list(db.execute(select(PaperTrade).where(PaperTrade.paper_account_id == acct.id, PaperTrade.epoch == acct.epoch)
                           .order_by(PaperTrade.executed_at.desc()).limit(page.limit).offset(page.offset)).scalars())


@router.get("/performance")
def performance(user: CurrentUser, db: DB, account_id: int = Query(...)) -> dict:
    acct = paper.get_account(db, user.id, account_id)
    return paper.performance(db, acct)


def _symbols(db, ids) -> dict[int, str]:
    return dict(db.execute(select(Instrument.id, Instrument.symbol).where(Instrument.id.in_(ids))).all())
