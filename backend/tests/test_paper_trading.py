"""Paper order → fill → ledger → position/cash, with injected clocks (no network)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from app.core.errors import ConflictError, ValidationFailed
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.providers.base import Quote
from app.models import PaperTrade, User
from app.paper_trading import service as paper
from tests.conftest import FAKE, make_instrument


@pytest.fixture
def setup(db):
    u = User(email="p@x.com", display_name="p", password_hash="x", default_market="US", preferences={})
    db.add(u)
    db.commit()
    inst = make_instrument(db, "PPP")
    md.ensure_history(db, inst)
    acct = paper.create_account(db, u.id, "Test", "USD", 100_000, fee_bps=10, min_fee=1, slippage_bps=10)
    return u, inst, acct


def _closed_time_before_last_session(inst):
    """A weekend/overnight instant strictly before the last completed session's open."""
    last = calendars.last_completed_session(inst.exchange)
    return calendars.session_open_utc(inst.exchange, last) - timedelta(hours=10), last


def test_market_order_queued_then_fills_at_next_open(db, setup):
    u, inst, acct = setup
    t0, last = _closed_time_before_last_session(inst)
    order = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "MARKET", 10, None, None, now=t0)
    assert order.status == "PENDING" and order.reserved_cash > 0
    paper.process_pending(db, acct, now=datetime.now(UTC))
    db.refresh(order)
    assert order.status == "FILLED"
    bars = md.load_bars(db, inst.id, last, last)
    trade = db.query(PaperTrade).filter_by(paper_order_id=order.id).one()
    open_ = Decimal(str(round(bars["open"].iloc[0], 6)))
    assert trade.reference_price == paper.q(open_)
    assert trade.execution_price == paper.q(open_ * Decimal("1.001"))
    assert trade.fees == paper.q(max(Decimal(1), trade.notional * Decimal("0.001")))
    rec = paper.reconcile(db, acct)
    assert rec["ok"], rec
    assert Decimal(rec["cash_from_ledger"]) == paper.q(Decimal(100_000) - trade.notional - trade.fees)


def test_sell_more_than_held_is_rejected_no_shorting(db, setup):
    u, inst, acct = setup
    o = paper.submit_order(db, u.id, acct.id, inst.id, "SELL", "MARKET", 1, None, None)
    assert o.status == "REJECTED" and "short" in o.reject_reason.lower()


def test_insufficient_buying_power_rejected(db, setup):
    u, inst, acct = setup
    o = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 10_000, 50, None)
    assert o.status == "REJECTED" and "buying power" in o.reject_reason


def test_fractional_and_currency_rejections(db, setup):
    u, inst, acct = setup
    assert paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "MARKET", 1.5, None, None).status == "REJECTED"
    inr = make_instrument(db, "INX", exchange="NSE", country="IN", currency="INR", provider_symbol="INX.NS")
    o = paper.submit_order(db, u.id, acct.id, inr.id, "BUY", "MARKET", 1, None, None)
    assert o.status == "REJECTED" and "currency" in o.reject_reason.lower()


def test_limit_buy_respects_limit(db, setup):
    u, inst, acct = setup
    t0, last = _closed_time_before_last_session(inst)
    bar = md.load_bars(db, inst.id, last, last).iloc[0]
    far = round(bar["low"] * 0.5, 2)  # never touched
    o1 = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 5, far, None, now=t0)
    touch = round((bar["low"] + min(bar["open"], bar["close"])) / 2, 2)  # between low and open → fills at limit
    o2 = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 5, touch, None, now=t0)
    paper.process_pending(db, acct)
    db.refresh(o1)
    db.refresh(o2)
    assert o1.status == "PENDING"
    assert o2.status == "FILLED"
    t = db.query(PaperTrade).filter_by(paper_order_id=o2.id).one()
    assert t.execution_price <= Decimal(str(touch))
    assert paper.reconcile(db, acct)["ok"]


def test_cancel_and_reservation_release(db, setup):
    u, inst, acct = setup
    o = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 5, 1, None)
    assert paper.account_summary(db, acct)["reserved_cash"] != "0.000000"
    paper.cancel_order(db, u.id, o.id)
    assert o.status == "CANCELLED"
    assert Decimal(paper.account_summary(db, acct)["reserved_cash"]) == 0
    with pytest.raises(ConflictError):
        paper.cancel_order(db, u.id, o.id)


def test_idempotency_key_prevents_duplicate_orders(db, setup):
    u, inst, acct = setup
    a = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 1, 1, "key-1")
    b = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "LIMIT", 1, 1, "key-1")
    assert a.id == b.id


def test_live_session_quote_fill_and_stale_quote(db, setup):
    u, inst, acct = setup
    # Pick an instant inside the last completed session.
    last = calendars.last_completed_session(inst.exchange)
    now = calendars.session_open_utc(inst.exchange, last) + timedelta(hours=1)
    FAKE.quote_override["PPP"] = Quote(price=50.0, timestamp=now - timedelta(minutes=2), source="fake:test")
    o = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "MARKET", 2, None, None, now=now)
    assert o.status == "FILLED"
    t = db.query(PaperTrade).filter_by(paper_order_id=o.id).one()
    assert t.execution_price == paper.q(Decimal("50") * Decimal("1.001"))
    FAKE.quote_override["PPP"] = Quote(price=50.0, timestamp=now - timedelta(hours=2), source="fake:test")
    o2 = paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "MARKET", 2, None, None, now=now)
    assert o2.status == "PENDING" and "stale" in o2.status_note


def test_round_trip_realized_pnl_and_reset(db, setup):
    u, inst, acct = setup
    last = calendars.last_completed_session(inst.exchange)
    now = calendars.session_open_utc(inst.exchange, last) + timedelta(hours=1)
    FAKE.quote_override["PPP"] = Quote(price=100.0, timestamp=now, source="fake")
    paper.submit_order(db, u.id, acct.id, inst.id, "BUY", "MARKET", 10, None, None, now=now)
    FAKE.quote_override["PPP"] = Quote(price=110.0, timestamp=now, source="fake")
    s = paper.submit_order(db, u.id, acct.id, inst.id, "SELL", "MARKET", 10, None, None, now=now)
    assert s.status == "FILLED"
    sell = db.query(PaperTrade).filter_by(paper_order_id=s.id).one()
    buy_cost = Decimal("100.1") * 10 + max(Decimal(1), Decimal("100.1") * 10 * Decimal("0.001"))
    expected = paper.q(sell.execution_price * 10 - sell.fees - buy_cost)
    assert sell.realized_pnl == expected
    assert paper.reconcile(db, acct)["ok"]
    with pytest.raises(ValidationFailed):
        paper.reset_account(db, u.id, acct.id, "wrong name")
    paper.reset_account(db, u.id, acct.id, "Test")
    assert acct.epoch == 2 and acct.cash_balance == Decimal("100000.000000")
    assert paper.reconcile(db, acct)["ok"]


def test_performance_curve(db, setup):
    u, inst, acct = setup
    perf = paper.performance(db, acct)
    assert perf["points"] and all(p["equity"] == pytest.approx(100_000) for p in perf["points"])
    assert isinstance(pd.Series([p["equity"] for p in perf["points"]]).iloc[-1], float)
