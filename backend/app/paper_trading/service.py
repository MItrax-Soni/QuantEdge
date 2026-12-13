"""Paper-trading engine — virtual capital only, no broker connectivity.

Simulated fill rules (docs/paper-trading-rules.md)
--------------------------------------------------
* Orders are good-till-cancelled, whole shares, long-only (no shorting, no margin), same currency as the account.
* Submission during the exchange session: the latest provider quote (close of the most recent 1-minute bar,
  provider-delayed) is used if it is at most ``MAX_QUOTE_AGE`` old.
    - MARKET: BUY at quote × (1 + slippage), SELL at quote × (1 − slippage).
    - LIMIT: marketable only if BUY quote <= limit / SELL quote >= limit; fill price is capped at the limit.
* Otherwise (market closed, stale quote, or non-marketable limit) the order stays PENDING and is evaluated against
  the first completed daily bar(s) whose session starts after the order time:
    - MARKET: fills at that session's open ± slippage.
    - LIMIT BUY: open <= limit → min(limit, open × (1 + slip)); else low <= limit → limit. SELL mirrors with high.
* Fees: max(min_fee, notional × fee_bps / 10 000), charged on every fill.
* Buying power = cash − cash reserved by pending buys. Reservations use the limit price, or for market orders the
  reference price × (1 + ``MARKET_RESERVE_BUFFER``). A fill that would make cash negative is rejected.
* Accounting: every cash movement is an append-only ledger row; ``cash_balance`` and positions are caches that
  reconcile to the ledger / fills of the current epoch. All money uses Decimal rounded half-even to 6 dp.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ProviderError, ValidationFailed
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.providers import get_provider
from app.models import Instrument, PaperAccount, PaperLedgerEntry, PaperOrder, PaperPosition, PaperTrade
from app.quant import performance as perf
from app.services.audit import audit

log = logging.getLogger("quantedge.paper")

Q6 = Decimal("0.000001")
MAX_QUOTE_AGE = timedelta(minutes=30)
MARKET_RESERVE_BUFFER = Decimal("0.05")
CURRENCY_COUNTRY = {"INR": "IN", "USD": "US"}


def q(x: Decimal | float | int | str) -> Decimal:
    return Decimal(str(x)).quantize(Q6, rounding=ROUND_HALF_EVEN)


@dataclass
class FillPrice:
    reference: Decimal
    price: Decimal
    source: str
    timestamp: datetime | None


# ------------------------------------------------------------------ accounts
def create_account(db: Session, user_id: int, name: str, base_currency: str, initial_capital: float, fee_bps: float, min_fee: float,
                   slippage_bps: float) -> PaperAccount:
    if base_currency not in CURRENCY_COUNTRY:
        raise ValidationFailed("base_currency must be INR or USD")
    if db.execute(select(PaperAccount).where(PaperAccount.user_id == user_id, PaperAccount.name == name)).scalar_one_or_none():
        raise ConflictError(f"A paper account named {name!r} already exists")
    cap = q(initial_capital)
    acct = PaperAccount(user_id=user_id, name=name, base_currency=base_currency, initial_capital=cap, cash_balance=cap,
                        fee_bps=q(fee_bps), min_fee=q(min_fee), slippage_bps=q(slippage_bps), epoch=1)
    db.add(acct)
    db.flush()
    db.add(PaperLedgerEntry(paper_account_id=acct.id, epoch=1, entry_type="DEPOSIT", amount=cap, balance_after=cap, description="Initial virtual capital"))
    audit(db, user_id, "paper.account.create", "paper_account", acct.id, initial_capital=str(cap), currency=base_currency)
    db.commit()
    return acct


def get_account(db: Session, user_id: int, account_id: int, *, lock: bool = False) -> PaperAccount:
    stmt = select(PaperAccount).where(PaperAccount.id == account_id)
    if lock:
        stmt = stmt.with_for_update()
    acct = db.execute(stmt).scalar_one_or_none()
    if acct is None or acct.user_id != user_id:
        raise NotFoundError(f"Paper account {account_id} not found")
    return acct


def _position(db: Session, acct: PaperAccount, instrument_id: int) -> PaperPosition | None:
    return db.execute(
        select(PaperPosition).where(PaperPosition.paper_account_id == acct.id, PaperPosition.instrument_id == instrument_id)
    ).scalar_one_or_none()


def _reserved_cash(db: Session, acct: PaperAccount, exclude_order: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(PaperOrder.reserved_cash), 0)).where(
        PaperOrder.paper_account_id == acct.id, PaperOrder.status == "PENDING", PaperOrder.side == "BUY", PaperOrder.epoch == acct.epoch
    )
    if exclude_order is not None:
        stmt = stmt.where(PaperOrder.id != exclude_order)
    return q(db.execute(stmt).scalar() or 0)


def _pending_sell_qty(db: Session, acct: PaperAccount, instrument_id: int) -> Decimal:
    v = db.execute(
        select(func.coalesce(func.sum(PaperOrder.quantity), 0)).where(
            PaperOrder.paper_account_id == acct.id, PaperOrder.status == "PENDING", PaperOrder.side == "SELL",
            PaperOrder.instrument_id == instrument_id, PaperOrder.epoch == acct.epoch,
        )
    ).scalar()
    return Decimal(str(v or 0))


def _fee(acct: PaperAccount, notional: Decimal) -> Decimal:
    return q(max(acct.min_fee, notional * acct.fee_bps / Decimal(10000)))


def _ledger(db: Session, acct: PaperAccount, entry_type: str, amount: Decimal, trade_id: int | None, desc: str) -> None:
    acct.cash_balance = q(acct.cash_balance + amount)
    db.add(PaperLedgerEntry(paper_account_id=acct.id, epoch=acct.epoch, entry_type=entry_type, amount=q(amount),
                            balance_after=acct.cash_balance, paper_trade_id=trade_id, description=desc))


# ------------------------------------------------------------------ orders
def _last_close(db: Session, inst: Instrument) -> tuple[Decimal, str] | None:
    bars = md.load_bars(db, inst.id, datetime.now(UTC).date() - timedelta(days=20), None)
    if bars.empty:
        return None
    return q(bars["close"].iloc[-1]), bars.index[-1].date().isoformat()


def submit_order(db: Session, user_id: int, account_id: int, instrument_id: int, side: str, order_type: str, quantity: float,
                 limit_price: float | None, idempotency_key: str | None, now: datetime | None = None) -> PaperOrder:
    now = now or datetime.now(UTC)
    acct = get_account(db, user_id, account_id, lock=True)
    if idempotency_key:
        dup = db.execute(select(PaperOrder).where(PaperOrder.paper_account_id == acct.id, PaperOrder.idempotency_key == idempotency_key)).scalar_one_or_none()
        if dup:
            db.rollback()
            return dup
    inst = md.get_instrument(db, instrument_id)
    side, order_type = side.upper(), order_type.upper()
    order = PaperOrder(paper_account_id=acct.id, instrument_id=inst.id, epoch=acct.epoch, order_type=order_type, side=side,
                       quantity=q(quantity), limit_price=q(limit_price) if limit_price is not None else None, status="PENDING",
                       idempotency_key=idempotency_key, created_at=now, updated_at=now)

    def reject(reason: str) -> PaperOrder:
        order.status, order.reject_reason = "REJECTED", reason
        db.add(order)
        audit(db, user_id, "paper.order.rejected", "paper_account", acct.id, reason=reason)
        db.commit()
        return order

    if side not in {"BUY", "SELL"} or order_type not in {"MARKET", "LIMIT"}:
        return reject("Unsupported side or order type")
    if Decimal(str(quantity)) != Decimal(str(quantity)).to_integral_value() or quantity <= 0:
        return reject("Quantity must be a positive whole number of shares")
    if not inst.is_active or inst.asset_type == "index":
        return reject("Instrument is not tradable (indices cannot be traded)")
    if inst.currency != acct.base_currency:
        return reject(f"Instrument currency {inst.currency} differs from account currency {acct.base_currency}; FX is not simulated")
    if order_type == "LIMIT" and (limit_price is None or limit_price <= 0):
        return reject("Limit orders require a positive limit price")
    if order_type == "MARKET" and limit_price is not None:
        return reject("Market orders must not carry a limit price")

    if side == "SELL":
        pos = _position(db, acct, inst.id)
        held = pos.quantity if pos else Decimal(0)
        available = held - _pending_sell_qty(db, acct, inst.id)
        if order.quantity > available:
            return reject(f"Insufficient holdings: {available.normalize()} shares available to sell; short selling is not supported")
    else:
        md.ensure_history(db, inst)
        if order_type == "LIMIT":
            ref = order.limit_price
        else:
            lc = _last_close(db, inst)
            if lc is None:
                return reject("No reference price available for this instrument (provider data unavailable)")
            ref = q(lc[0] * (1 + MARKET_RESERVE_BUFFER))
        notional = q(ref * order.quantity)
        reserve = q(notional + _fee(acct, notional))
        buying_power = acct.cash_balance - _reserved_cash(db, acct)
        if reserve > buying_power:
            return reject(f"Insufficient buying power: requires about {reserve} {acct.base_currency}, available {q(buying_power)}")
        order.reserved_cash = reserve

    db.add(order)
    db.flush()
    audit(db, user_id, "paper.order.submit", "paper_order", order.id, side=side, type=order_type, qty=str(order.quantity))
    _try_immediate_fill(db, acct, order, inst, now)
    db.commit()
    return order


def _quote_fill(acct: PaperAccount, order: PaperOrder, quote_price: Decimal, source: str, ts: datetime) -> FillPrice | None:
    slip = acct.slippage_bps / Decimal(10000)
    if order.side == "BUY":
        px = q(quote_price * (1 + slip))
        if order.order_type == "LIMIT":
            if quote_price > order.limit_price:
                return None
            px = min(px, order.limit_price)
    else:
        px = q(quote_price * (1 - slip))
        if order.order_type == "LIMIT":
            if quote_price < order.limit_price:
                return None
            px = max(px, order.limit_price)
    return FillPrice(reference=q(quote_price), price=px, source=source, timestamp=ts)


def _try_immediate_fill(db: Session, acct: PaperAccount, order: PaperOrder, inst: Instrument, now: datetime) -> None:
    if not calendars.is_market_open(inst.exchange, now):
        order.status_note = "Market closed — queued for the next session open"
        return
    try:
        quote = get_provider(inst.provider).get_quote(inst.provider_symbol)
    except (ProviderError, NotImplementedError) as e:
        order.status_note = f"Quote unavailable ({getattr(e, 'message', e)}); will evaluate against the next completed bar"
        return
    if now - quote.timestamp > MAX_QUOTE_AGE:
        order.status_note = f"Latest quote is stale ({quote.timestamp.isoformat()}); will evaluate against the next completed bar"
        return
    fp = _quote_fill(acct, order, q(quote.price), quote.source, quote.timestamp)
    if fp is None:
        order.status_note = "Limit not marketable at the current quote; resting until conditions are met"
        return
    _fill(db, acct, order, fp)


def _bar_fill(acct: PaperAccount, order: PaperOrder, bar: pd.Series, session: str) -> FillPrice | None:
    slip = acct.slippage_bps / Decimal(10000)
    o, h, lo = q(bar["open"]), q(bar["high"]), q(bar["low"])
    src = f"daily bar {session}"
    if order.order_type == "MARKET":
        px = q(o * (1 + slip)) if order.side == "BUY" else q(o * (1 - slip))
        return FillPrice(o, px, src + " open", None)
    lim = order.limit_price
    if order.side == "BUY":
        if o <= lim:
            return FillPrice(o, min(lim, q(o * (1 + slip))), src + " open (limit marketable at open)", None)
        if lo <= lim:
            return FillPrice(lim, lim, src + " intraday low touched limit", None)
    else:
        if o >= lim:
            return FillPrice(o, max(lim, q(o * (1 - slip))), src + " open (limit marketable at open)", None)
        if h >= lim:
            return FillPrice(lim, lim, src + " intraday high touched limit", None)
    return None


def _fill(db: Session, acct: PaperAccount, order: PaperOrder, fp: FillPrice, executed_at: datetime | None = None) -> None:
    if db.execute(select(PaperTrade.id).where(PaperTrade.paper_order_id == order.id)).first():
        raise ConflictError("Order already filled")  # duplicate-fill guard (also enforced by a unique constraint)
    qty = order.quantity
    notional = q(fp.price * qty)
    fee = _fee(acct, notional)
    slippage = q(abs(fp.price - fp.reference) * qty)
    pos = _position(db, acct, order.instrument_id)
    realized = None
    if order.side == "BUY":
        available = acct.cash_balance - _reserved_cash(db, acct, exclude_order=order.id)
        if notional + fee > available:
            order.status, order.reject_reason, order.reserved_cash = "REJECTED", f"Insufficient cash at fill time (needed {q(notional + fee)}, available {q(available)})", Decimal(0)
            return
    else:
        if pos is None or pos.quantity < qty:
            order.status, order.reject_reason = "REJECTED", "Insufficient holdings at fill time"
            return
    trade = PaperTrade(paper_order_id=order.id, paper_account_id=acct.id, instrument_id=order.instrument_id, epoch=acct.epoch, side=order.side,
                       quantity=qty, reference_price=fp.reference, execution_price=fp.price, notional=notional, fees=fee, slippage=slippage,
                       price_source=fp.source[:80], price_timestamp=fp.timestamp, executed_at=executed_at or datetime.now(UTC))
    db.add(trade)
    db.flush()
    if order.side == "BUY":
        _ledger(db, acct, "BUY", -notional, trade.id, f"Buy {qty.normalize()} @ {fp.price}")
        _ledger(db, acct, "FEE", -fee, trade.id, "Commission")
        if pos is None:
            pos = PaperPosition(paper_account_id=acct.id, instrument_id=order.instrument_id, quantity=Decimal(0), average_cost=Decimal(0), realized_pnl=Decimal(0))
            db.add(pos)
        new_qty = pos.quantity + qty
        pos.average_cost = q((pos.quantity * pos.average_cost + notional + fee) / new_qty)
        pos.quantity = new_qty
    else:
        _ledger(db, acct, "SELL", notional, trade.id, f"Sell {qty.normalize()} @ {fp.price}")
        _ledger(db, acct, "FEE", -fee, trade.id, "Commission")
        realized = q((fp.price - pos.average_cost) * qty - fee)
        pos.quantity = pos.quantity - qty
        pos.realized_pnl = q(pos.realized_pnl + realized)
        if pos.quantity == 0:
            pos.average_cost = Decimal(0)
    trade.realized_pnl = realized
    if acct.cash_balance < 0:
        raise ConflictError("Simulated fill would create negative cash")  # invariant; transaction is rolled back
    order.status, order.reserved_cash, order.updated_at = "FILLED", Decimal(0), datetime.now(UTC)
    order.status_note = f"Filled via {fp.source}"


def process_pending(db: Session, acct: PaperAccount, now: datetime | None = None) -> int:
    """Evaluate PENDING orders against completed bars after their submission (and live quotes during sessions)."""
    now = now or datetime.now(UTC)
    pending = list(
        db.execute(select(PaperOrder).where(PaperOrder.paper_account_id == acct.id, PaperOrder.status == "PENDING", PaperOrder.epoch == acct.epoch)
                   .order_by(PaperOrder.created_at, PaperOrder.id)).scalars()
    )
    filled = 0
    for order in pending:
        inst = db.get(Instrument, order.instrument_id)
        if inst is None:
            continue
        md.ensure_history(db, inst)
        created = order.created_at if order.created_at.tzinfo else order.created_at.replace(tzinfo=UTC)
        bars = md.load_bars(db, inst.id, created.date() - timedelta(days=1), None)
        done = False
        for d, bar in bars.iterrows():
            if calendars.session_open_utc(inst.exchange, d.date()) < created:
                continue  # session started before the order existed
            fp = _bar_fill(acct, order, bar, d.date().isoformat())
            if fp is not None:
                exec_at = calendars.session_open_utc(inst.exchange, d.date())
                _fill(db, acct, order, fp, executed_at=exec_at)
                done = True
                break
        if not done and order.status == "PENDING":
            _try_immediate_fill(db, acct, order, inst, now)
        if order.status == "FILLED":
            filled += 1
    db.commit()
    return filled


def cancel_order(db: Session, user_id: int, order_id: int) -> PaperOrder:
    order = db.get(PaperOrder, order_id)
    if order is None:
        raise NotFoundError(f"Order {order_id} not found")
    acct = get_account(db, user_id, order.paper_account_id, lock=True)
    process_pending(db, acct)  # an order that already crossed must not be cancelled retroactively
    db.refresh(order)
    if order.status != "PENDING":
        raise ConflictError(f"Only pending orders can be cancelled (order is {order.status})")
    order.status, order.reserved_cash, order.status_note = "CANCELLED", Decimal(0), "Cancelled by user"
    audit(db, user_id, "paper.order.cancel", "paper_order", order.id)
    db.commit()
    return order


def reset_account(db: Session, user_id: int, account_id: int, confirm_name: str) -> PaperAccount:
    acct = get_account(db, user_id, account_id, lock=True)
    if confirm_name != acct.name:
        raise ValidationFailed("Confirmation does not match the account name; reset aborted")
    for o in db.execute(select(PaperOrder).where(PaperOrder.paper_account_id == acct.id, PaperOrder.status == "PENDING")).scalars():
        o.status, o.reserved_cash, o.status_note = "CANCELLED", Decimal(0), "Cancelled by account reset"
    for p in db.execute(select(PaperPosition).where(PaperPosition.paper_account_id == acct.id)).scalars():
        db.delete(p)
    acct.epoch += 1
    acct.cash_balance = Decimal(0)
    acct.last_reset_at = datetime.now(UTC)
    _ledger(db, acct, "DEPOSIT", acct.initial_capital, None, f"Reset: new epoch {acct.epoch}")
    audit(db, user_id, "paper.account.reset", "paper_account", acct.id, epoch=acct.epoch)
    db.commit()
    return acct


# ------------------------------------------------------------------ views
def reconcile(db: Session, acct: PaperAccount) -> dict:
    ledger_sum = q(db.execute(select(func.coalesce(func.sum(PaperLedgerEntry.amount), 0)).where(
        PaperLedgerEntry.paper_account_id == acct.id, PaperLedgerEntry.epoch == acct.epoch)).scalar() or 0)
    trades = db.execute(select(PaperTrade.instrument_id, PaperTrade.side, PaperTrade.quantity).where(
        PaperTrade.paper_account_id == acct.id, PaperTrade.epoch == acct.epoch)).all()
    net: dict[int, Decimal] = {}
    for iid, side, qty in trades:
        net[iid] = net.get(iid, Decimal(0)) + (qty if side == "BUY" else -qty)
    pos = {p.instrument_id: p.quantity for p in db.execute(select(PaperPosition).where(PaperPosition.paper_account_id == acct.id)).scalars()}
    diffs = [{"instrument_id": i, "from_fills": str(net.get(i, 0)), "position": str(pos.get(i, 0))}
             for i in set(net) | set(pos) if q(net.get(i, 0)) != q(pos.get(i, 0))]
    negatives = [i for i, v in pos.items() if v < 0]
    return {
        "ok": ledger_sum == q(acct.cash_balance) and not diffs and not negatives and acct.cash_balance >= 0,
        "cash_from_ledger": str(ledger_sum),
        "cash_cached": str(q(acct.cash_balance)),
        "position_differences": diffs,
        "negative_positions": negatives,
        "epoch": acct.epoch,
    }


def positions_view(db: Session, acct: PaperAccount) -> list[dict]:
    rows = list(db.execute(select(PaperPosition).where(PaperPosition.paper_account_id == acct.id)).scalars())
    out = []
    for p in rows:
        inst = db.get(Instrument, p.instrument_id)
        lc = _last_close(db, inst) if inst else None
        last = lc[0] if lc else None
        mv = q(last * p.quantity) if last is not None else None
        out.append({
            "instrument_id": p.instrument_id, "symbol": inst.symbol if inst else None, "exchange": inst.exchange if inst else None,
            "quantity": str(p.quantity.normalize()), "average_cost": str(p.average_cost), "last_price": str(last) if last is not None else None,
            "price_as_of": lc[1] if lc else None, "price_basis": "last completed session close",
            "market_value": str(mv) if mv is not None else None,
            "unrealized_pnl": str(q((last - p.average_cost) * p.quantity)) if last is not None and p.quantity > 0 else "0",
            "realized_pnl": str(p.realized_pnl),
        })
    return out


def account_summary(db: Session, acct: PaperAccount) -> dict:
    positions = positions_view(db, acct)
    mv = sum((Decimal(p["market_value"]) for p in positions if p["market_value"]), Decimal(0))
    unreal = sum((Decimal(p["unrealized_pnl"]) for p in positions), Decimal(0))
    realized = q(db.execute(select(func.coalesce(func.sum(PaperTrade.realized_pnl), 0)).where(
        PaperTrade.paper_account_id == acct.id, PaperTrade.epoch == acct.epoch)).scalar() or 0)
    fees = q(db.execute(select(func.coalesce(func.sum(PaperTrade.fees), 0)).where(
        PaperTrade.paper_account_id == acct.id, PaperTrade.epoch == acct.epoch)).scalar() or 0)
    reserved = _reserved_cash(db, acct)
    equity = q(acct.cash_balance + mv)
    return {
        "id": acct.id, "name": acct.name, "base_currency": acct.base_currency, "market": CURRENCY_COUNTRY[acct.base_currency],
        "initial_capital": str(acct.initial_capital), "cash_balance": str(acct.cash_balance), "reserved_cash": str(reserved),
        "buying_power": str(q(acct.cash_balance - reserved)), "positions_value": str(q(mv)), "equity": str(equity),
        "total_pnl": str(q(equity - acct.initial_capital)), "realized_pnl": str(realized), "unrealized_pnl": str(q(unreal)),
        "fees_paid": str(fees), "fee_bps": str(acct.fee_bps), "min_fee": str(acct.min_fee), "slippage_bps": str(acct.slippage_bps),
        "epoch": acct.epoch, "created_at": acct.created_at.isoformat(), "last_reset_at": acct.last_reset_at.isoformat() if acct.last_reset_at else None,
        "positions": positions, "simulation": True,
    }


def performance(db: Session, acct: PaperAccount) -> dict:
    """Daily equity reconstructed from the ledger and fills, valued at each session's close."""
    exchange = "NSE" if acct.base_currency == "INR" else "NYSE"
    epoch_start = acct.last_reset_at or acct.created_at
    epoch_start = epoch_start if epoch_start.tzinfo else epoch_start.replace(tzinfo=UTC)
    start = epoch_start.date()
    end = calendars.last_completed_session(exchange)
    all_sessions = [s.date() for s in calendars.sessions(exchange, start - timedelta(days=10), max(end, start))]
    # Anchor the curve at the last session on/before the epoch start so a new account has a starting point.
    before = [s for s in all_sessions if s <= start]
    sessions = ([before[-1]] if before else []) + [s for s in all_sessions if s > start and s <= end]
    ledger = list(db.execute(select(PaperLedgerEntry).where(PaperLedgerEntry.paper_account_id == acct.id, PaperLedgerEntry.epoch == acct.epoch)
                             .order_by(PaperLedgerEntry.id)).scalars())
    trades = list(db.execute(select(PaperTrade).where(PaperTrade.paper_account_id == acct.id, PaperTrade.epoch == acct.epoch)
                             .order_by(PaperTrade.executed_at)).scalars())
    closes = {}
    for iid in {t.instrument_id for t in trades}:
        closes[iid] = md.load_bars(db, iid, start - timedelta(days=10), None)["close"]
    points = []
    for s in sessions:
        cutoff = datetime.combine(s, datetime.max.time(), tzinfo=calendars.exchange_tz(exchange)).astimezone(UTC)
        # Deposits from the ledger; trade cash flows dated by simulated execution time (bar-based fills can be
        # booked after the session they belong to, so ledger booking time is not the economic time).
        cash = sum((e.amount for e in ledger if e.entry_type == "DEPOSIT"), Decimal(0))
        holdings: dict[int, Decimal] = {}
        for t in trades:
            ex = t.executed_at if t.executed_at.tzinfo else t.executed_at.replace(tzinfo=UTC)
            if ex <= cutoff:
                holdings[t.instrument_id] = holdings.get(t.instrument_id, Decimal(0)) + (t.quantity if t.side == "BUY" else -t.quantity)
                cash += (-(t.notional + t.fees)) if t.side == "BUY" else (t.notional - t.fees)
        value = Decimal(0)
        for iid, qty in holdings.items():
            if qty == 0:
                continue
            c = closes[iid].loc[: pd.Timestamp(s)]
            if len(c):
                value += q(c.iloc[-1]) * qty
        points.append({"date": s.isoformat(), "equity": float(cash + value), "cash": float(cash)})
    eq = pd.Series([p["equity"] for p in points], dtype=float)
    return {
        "account_id": acct.id, "currency": acct.base_currency, "points": points,
        "total_return": perf.finite_or_none(perf.total_return(eq)) if len(eq) > 1 else None,
        "max_drawdown": perf.finite_or_none(perf.max_drawdown(eq)) if len(eq) > 1 else None,
        "valuation": "Holdings valued at each session's close; cash from the immutable ledger.",
    }
