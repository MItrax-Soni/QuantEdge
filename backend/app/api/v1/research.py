"""Watchlists, strategies, backtests and jobs."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, Paging
from app.backtesting import service as bt
from app.core.errors import ConflictError, NotFoundError
from app.core.middleware import expensive_limit
from app.market_data import service as md
from app.market_data.snapshots import snapshots
from app.models import BacktestRun, BacktestTrade, Instrument, JobRun, Strategy, Watchlist, WatchlistItem
from app.schemas.common import (
    Accepted,
    BacktestRunIn,
    BacktestRunOut,
    BacktestTradeOut,
    InstrumentOut,
    JobOut,
    StrategyCreateIn,
    StrategyOut,
    StrategyUpdateIn,
    StrategyVersionOut,
    WatchlistCreateIn,
    WatchlistItemIn,
)
from app.services.audit import audit
from app.strategies import service as strategies
from app.strategies.definitions import CATALOG

router = APIRouter()


# ------------------------------------------------------------------ watchlists
def _owned_watchlist(db, user_id: int, wid: int) -> Watchlist:
    wl = db.get(Watchlist, wid)
    if wl is None or wl.user_id != user_id:
        raise NotFoundError(f"Watchlist {wid} not found")
    return wl


def _watchlist_out(db, wl: Watchlist) -> dict:
    ids = [it.instrument_id for it in wl.items]
    insts = list(db.execute(select(Instrument).where(Instrument.id.in_(ids))).scalars()) if ids else []
    snaps = snapshots(db, insts)
    return {
        "id": wl.id,
        "name": wl.name,
        "created_at": wl.created_at,
        "items": [{"instrument": InstrumentOut.model_validate(i).model_dump(), "snapshot": snaps[i.id]} for i in insts],
    }


@router.get("/watchlists", tags=["watchlists"])
def list_watchlists(user: CurrentUser, db: DB) -> list[dict]:
    wls = db.execute(select(Watchlist).where(Watchlist.user_id == user.id).order_by(Watchlist.created_at)).scalars()
    return [_watchlist_out(db, w) for w in wls]


@router.post("/watchlists", tags=["watchlists"], status_code=201)
def create_watchlist(body: WatchlistCreateIn, user: CurrentUser, db: DB) -> dict:
    wl = Watchlist(user_id=user.id, name=body.name.strip())
    db.add(wl)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("A watchlist with that name already exists") from e
    return _watchlist_out(db, wl)


@router.delete("/watchlists/{watchlist_id}", tags=["watchlists"], status_code=204)
def delete_watchlist(watchlist_id: int, user: CurrentUser, db: DB) -> Response:
    wl = _owned_watchlist(db, user.id, watchlist_id)
    db.delete(wl)
    db.commit()
    return Response(status_code=204)


@router.post("/watchlists/{watchlist_id}/items", tags=["watchlists"], status_code=201)
def add_watchlist_item(watchlist_id: int, body: WatchlistItemIn, user: CurrentUser, db: DB) -> dict:
    wl = _owned_watchlist(db, user.id, watchlist_id)
    md.get_instrument(db, body.instrument_id)
    if any(it.instrument_id == body.instrument_id for it in wl.items):
        raise ConflictError("Instrument already in watchlist")
    wl.items.append(WatchlistItem(instrument_id=body.instrument_id))
    db.commit()
    db.refresh(wl)
    return _watchlist_out(db, wl)


@router.delete("/watchlists/{watchlist_id}/items/{instrument_id}", tags=["watchlists"], status_code=204)
def remove_watchlist_item(watchlist_id: int, instrument_id: int, user: CurrentUser, db: DB) -> Response:
    wl = _owned_watchlist(db, user.id, watchlist_id)
    item = next((it for it in wl.items if it.instrument_id == instrument_id), None)
    if item is None:
        raise NotFoundError("Instrument not in watchlist")
    wl.items.remove(item)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ strategies
@router.get("/strategies/catalog", tags=["strategies"])
def strategy_catalog(user: CurrentUser) -> list[dict]:
    return [
        {
            "type": d.type,
            "name": d.name,
            "description": d.description,
            "entry_logic": d.entry_logic,
            "exit_logic": d.exit_logic,
            "long_only": True,
            "params": {
                k: {"kind": p.kind, "default": p.default, "min": p.minimum, "max": p.maximum, "description": p.description}
                for k, p in d.params.items()
            },
        }
        for d in CATALOG.values()
    ]


@router.get("/strategies", response_model=list[StrategyOut], tags=["strategies"])
def list_strategies(user: CurrentUser, db: DB, page: Paging) -> list[Strategy]:
    return list(
        db.execute(
            select(Strategy).where(Strategy.user_id == user.id).order_by(Strategy.updated_at.desc()).limit(page.limit).offset(page.offset)
        ).scalars()
    )


@router.post("/strategies", response_model=StrategyOut, status_code=201, tags=["strategies"])
def create_strategy(body: StrategyCreateIn, user: CurrentUser, db: DB) -> Strategy:
    return strategies.create(db, user.id, body.name, body.strategy_type, body.config.model_dump(), body.description)


@router.get("/strategies/{strategy_id}", tags=["strategies"])
def get_strategy(strategy_id: int, user: CurrentUser, db: DB) -> dict:
    s = strategies.get_owned(db, user.id, strategy_id)
    return {
        "strategy": StrategyOut.model_validate(s).model_dump(),
        "versions": [StrategyVersionOut.model_validate(v).model_dump() for v in strategies.versions(db, user.id, strategy_id)],
    }


@router.put("/strategies/{strategy_id}", response_model=StrategyOut, tags=["strategies"])
def update_strategy(strategy_id: int, body: StrategyUpdateIn, user: CurrentUser, db: DB) -> Strategy:
    return strategies.update(db, user.id, strategy_id, body.name, body.config.model_dump() if body.config else None, body.description)


@router.post("/strategies/{strategy_id}/clone", response_model=StrategyOut, status_code=201, tags=["strategies"])
def clone_strategy(strategy_id: int, user: CurrentUser, db: DB) -> Strategy:
    return strategies.clone(db, user.id, strategy_id)


@router.delete("/strategies/{strategy_id}", status_code=204, tags=["strategies"])
def delete_strategy(strategy_id: int, user: CurrentUser, db: DB) -> Response:
    s = strategies.get_owned(db, user.id, strategy_id)
    audit(db, user.id, "strategy.delete", "strategy", s.id)
    db.delete(s)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ backtests
@router.post("/backtests/run", response_model=Accepted, status_code=202, tags=["backtests"], dependencies=[Depends(expensive_limit)])
def run_backtest(body: BacktestRunIn, user: CurrentUser, db: DB) -> Accepted:
    run = bt.create_run(db, user.id, body.model_dump())
    return Accepted(job_id=run.job_id or 0, entity_id=run.id, status=run.status)


@router.get("/backtests", response_model=list[BacktestRunOut], tags=["backtests"])
def list_backtests(user: CurrentUser, db: DB, page: Paging) -> list[BacktestRun]:
    return bt.list_runs(db, user.id, page.limit, page.offset)


@router.get("/backtests/{run_id}", response_model=BacktestRunOut, tags=["backtests"])
def get_backtest(run_id: int, user: CurrentUser, db: DB) -> BacktestRun:
    return bt.get_owned(db, user.id, run_id)


@router.get("/backtests/{run_id}/trades", response_model=list[BacktestTradeOut], tags=["backtests"])
def backtest_trades(run_id: int, user: CurrentUser, db: DB, page: Paging) -> list[BacktestTrade]:
    bt.get_owned(db, user.id, run_id)
    return list(
        db.execute(
            select(BacktestTrade)
            .where(BacktestTrade.backtest_run_id == run_id)
            .order_by(BacktestTrade.executed_date, BacktestTrade.id)
            .limit(page.limit)
            .offset(page.offset)
        ).scalars()
    )


@router.get("/backtests/{run_id}/equity-curve", tags=["backtests"])
def backtest_equity(run_id: int, user: CurrentUser, db: DB) -> dict:
    run = bt.get_owned(db, user.id, run_id)
    return {"run_id": run.id, "currency": run.currency, "points": run.equity_curve or [], "round_trips": run.round_trips or []}


@router.get("/backtests/{run_id}/export.csv", tags=["backtests", "reports"])
def export_backtest_trades(run_id: int, user: CurrentUser, db: DB) -> Response:
    run = bt.get_owned(db, user.id, run_id)
    trades = db.execute(select(BacktestTrade).where(BacktestTrade.backtest_run_id == run.id).order_by(BacktestTrade.id)).scalars()
    symbols = dict(db.execute(select(Instrument.id, Instrument.symbol).where(Instrument.id.in_(run.instrument_ids))).all())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["run_id", "symbol", "side", "signal_date", "executed_date", "reference_price", "execution_price", "quantity",
                "notional", "fees", "slippage_cost", "realized_pnl", "cash_after", "reason", "currency"])
    for t in trades:
        w.writerow([run.id, symbols.get(t.instrument_id), t.side, t.signal_date, t.executed_date, t.reference_price, t.execution_price,
                    t.quantity, t.notional, t.fees, t.slippage_cost, t.realized_pnl, t.cash_after, t.reason, run.currency])
    return Response(
        buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="quantedge-backtest-{run.id}-trades.csv"'}
    )


@router.delete("/backtests/{run_id}", status_code=204, tags=["backtests"])
def delete_backtest(run_id: int, user: CurrentUser, db: DB) -> Response:
    run = bt.get_owned(db, user.id, run_id)
    if run.status in {"queued", "running"}:
        raise ConflictError("Cannot delete a backtest that is still running")
    db.delete(run)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ jobs
@router.get("/jobs", response_model=list[JobOut], tags=["jobs"])
def list_jobs(user: CurrentUser, db: DB, page: Paging) -> list[JobRun]:
    return list(
        db.execute(select(JobRun).where(JobRun.user_id == user.id).order_by(JobRun.created_at.desc()).limit(page.limit).offset(page.offset)).scalars()
    )


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def get_job(job_id: int, user: CurrentUser, db: DB) -> JobRun:
    job = db.get(JobRun, job_id)
    if job is None or job.user_id != user.id:
        raise NotFoundError(f"Job {job_id} not found")
    return job
