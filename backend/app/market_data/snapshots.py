"""Latest-session snapshots computed only from stored, validated bars (no live quotes are implied)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.market_data import calendars
from app.models import Instrument, MarketBar


def snapshots(db: Session, instruments: list[Instrument]) -> dict[int, dict]:
    if not instruments:
        return {}
    ids = [i.id for i in instruments]
    rn = func.row_number().over(partition_by=MarketBar.instrument_id, order_by=MarketBar.session_date.desc()).label("rn")
    sub = (
        select(MarketBar.instrument_id, MarketBar.session_date, MarketBar.close, MarketBar.adj_close, MarketBar.volume, rn)
        .where(MarketBar.instrument_id.in_(ids), MarketBar.interval == "1d")
        .subquery()
    )
    rows = db.execute(select(sub).where(sub.c.rn <= 2)).all()
    by: dict[int, list] = {}
    for r in rows:
        by.setdefault(r.instrument_id, []).append(r)
    last_done_cache: dict[str, str] = {}
    out: dict[int, dict] = {}
    for inst in instruments:
        bars = sorted(by.get(inst.id, []), key=lambda r: r.session_date)
        if inst.exchange not in last_done_cache:
            last_done_cache[inst.exchange] = calendars.last_completed_session(inst.exchange).isoformat()
        if not bars:
            out[inst.id] = {"has_data": False, "last_completed_exchange_session": last_done_cache[inst.exchange]}
            continue
        last = bars[-1]
        prev = bars[-2] if len(bars) > 1 else None
        change = None
        if prev is not None and prev.close and last.close:
            # Change on the adjusted basis when available so ex-dividend days are not shown as drops.
            if last.adj_close and prev.adj_close:
                change = float(last.adj_close) / float(prev.adj_close) - 1
            else:
                change = float(last.close) / float(prev.close) - 1
        out[inst.id] = {
            "has_data": True,
            "last_session": last.session_date.isoformat(),
            "last_close": float(last.close),
            "previous_close": float(prev.close) if prev is not None else None,
            "change_pct": change,
            "volume": int(last.volume),
            "last_completed_exchange_session": last_done_cache[inst.exchange],
            "is_stale": last.session_date.isoformat() < last_done_cache[inst.exchange],
        }
    return out
