"""Backtest orchestration: validation → data load → signals → simulation → metrics → persistence."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtesting.engine import (
    ENGINE_VERSION,
    BacktestSettings,
    CostModel,
    benchmark_curve,
    data_fingerprint,
    run_backtest,
)
from app.core.errors import NotFoundError, ValidationFailed
from app.db.session import SessionLocal
from app.jobs.runner import JobContext, create_job, submit
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.instrument_seed import default_benchmark
from app.models import BacktestRun, BacktestTrade, Instrument, Strategy
from app.quant import performance as perf
from app.services.audit import audit
from app.strategies import service as strategy_service
from app.strategies.definitions import CATALOG, generate_signals

MAX_INSTRUMENTS = 10


def _dec(x: float | None) -> Decimal | None:
    return None if x is None else Decimal(str(round(float(x), 6)))


def validate_request(db: Session, user_id: int, req: dict) -> tuple[Strategy, list[Instrument], Instrument | None]:
    strategy = strategy_service.get_owned(db, user_id, req["strategy_id"])
    ids = list(dict.fromkeys(req["instrument_ids"]))
    if not 1 <= len(ids) <= MAX_INSTRUMENTS:
        raise ValidationFailed(f"Select between 1 and {MAX_INSTRUMENTS} instruments")
    insts = [md.get_instrument(db, i) for i in ids]
    if any(i.asset_type == "index" for i in insts):
        raise ValidationFailed("Indices are not tradable; choose equities or ETFs (indices can be used as benchmark)")
    currencies = {i.currency for i in insts}
    if len(currencies) > 1:
        raise ValidationFailed("All instruments must share one currency; QuantEdge does not silently convert INR/USD")
    groups = {calendars.calendar_code(i.exchange) for i in insts}
    if len(groups) > 1:
        raise ValidationFailed("All instruments must trade on the same exchange calendar (India or US)")
    if req["start_date"] >= req["end_date"]:
        raise ValidationFailed("start_date must be before end_date")
    if req["end_date"] > date.today():
        raise ValidationFailed("end_date cannot be in the future")
    if (req["end_date"] - req["start_date"]).days < 30:
        raise ValidationFailed("Backtest window must span at least 30 days")
    ccy = req.get("currency") or insts[0].currency
    if ccy != insts[0].currency:
        raise ValidationFailed(f"Base currency {ccy} does not match instrument currency {insts[0].currency}; FX conversion is not supported")
    bench = None
    if req.get("benchmark_instrument_id"):
        bench = md.get_instrument(db, req["benchmark_instrument_id"])
        if bench.currency != insts[0].currency:
            raise ValidationFailed("Benchmark currency must match the instruments' currency")
    else:
        bench = default_benchmark(db, insts[0].country)
    return strategy, insts, bench


def create_run(db: Session, user_id: int, req: dict) -> BacktestRun:
    strategy, insts, bench = validate_request(db, user_id, req)
    version = strategy_service.current_version(db, strategy)
    name = req.get("name") or f"{strategy.name} v{strategy.version} · {', '.join(i.symbol for i in insts)}"
    run = BacktestRun(
        user_id=user_id,
        strategy_id=strategy.id,
        strategy_version_id=version.id,
        name=name[:200],
        status="queued",
        start_date=req["start_date"],
        end_date=req["end_date"],
        initial_capital=_dec(req["initial_capital"]),
        currency=insts[0].currency,
        instrument_ids=[i.id for i in insts],
        benchmark_instrument_id=bench.id if bench else None,
        config={
            "strategy_type": strategy.strategy_type,
            "strategy_version": strategy.version,
            "strategy_config": version.config,
            "fee_bps": req.get("fee_bps", 5.0),
            "min_fee": req.get("min_fee", 0.0),
            "slippage_bps": req.get("slippage_bps", 5.0),
            "rf_annual": req.get("rf_annual", 0.0),
        },
        engine_version=ENGINE_VERSION,
    )
    db.add(run)
    db.flush()
    job = create_job(db, user_id, "backtest", "backtest_run", run.id)
    run.job_id = job.id
    audit(db, user_id, "backtest.create", "backtest_run", run.id)
    db.commit()
    submit(job.id, lambda ctx, rid=run.id: execute_run(rid, ctx))
    return run


def _warmup_days(strategy_type: str, params: dict) -> int:
    sessions = CATALOG[strategy_type].warmup(params) + max(int(params.get("skip", 0)), 0) + 5
    return int(sessions * 1.6) + 15  # sessions → calendar days with holiday margin


def execute_run(run_id: int, ctx: JobContext | None = None) -> None:
    with SessionLocal() as db:
        run = db.get(BacktestRun, run_id)
        if run is None:
            return
        run.status = "running"
        db.commit()
        try:
            _execute(db, run, ctx)
            run.status = "succeeded"
            run.completed_at = datetime.now(UTC)
            db.commit()
        except Exception as e:
            db.rollback()
            run = db.get(BacktestRun, run_id)
            assert run is not None
            run.status, run.error, run.completed_at = "failed", getattr(e, "message", None) or str(e), datetime.now(UTC)
            db.commit()
            raise


def _execute(db: Session, run: BacktestRun, ctx: JobContext | None) -> None:
    cfg = run.config
    scfg = cfg["strategy_config"]
    stype = cfg["strategy_type"]
    insts = [md.get_instrument(db, i) for i in run.instrument_ids]
    exchange = insts[0].exchange
    load_start = run.start_date - timedelta(days=_warmup_days(stype, scfg["params"]))

    bars: dict[int, pd.DataFrame] = {}
    signals: dict[int, pd.Series] = {}
    data_ref: dict = {"instruments": [], "load_start": load_start.isoformat()}
    for k, inst in enumerate(insts):
        if ctx:
            ctx.progress(0.1 + 0.5 * k / len(insts), f"Loading data for {inst.symbol}")
        df = md.require_bars(db, inst, load_start, run.end_date, min_rows=30)
        bars[inst.id] = df
        sig_input = df[["adj_open", "adj_high", "adj_low", "adj_close", "volume"]].rename(
            columns={"adj_open": "open", "adj_high": "high", "adj_low": "low", "adj_close": "close"}
        )
        signals[inst.id] = generate_signals(stype, scfg["params"], sig_input)
        window = df.loc[pd.Timestamp(run.start_date) : pd.Timestamp(run.end_date)]
        expected = len(calendars.sessions(inst.exchange, run.start_date, run.end_date))
        data_ref["instruments"].append(
            {
                "instrument_id": inst.id,
                "symbol": inst.symbol,
                "provider": inst.provider,
                "provider_symbol": inst.provider_symbol,
                "first_session": window.index[0].date().isoformat() if len(window) else None,
                "last_session": window.index[-1].date().isoformat() if len(window) else None,
                "bars": len(window),
                "expected_calendar_sessions": expected,
                "coverage": round(len(window) / expected, 4) if expected else None,
                "sha256": data_fingerprint(df.loc[: pd.Timestamp(run.end_date)]),
            }
        )
        first_bar = window.index[0].date() if len(window) else None
        if first_bar is None or (first_bar - run.start_date).days > 10:
            raise ValidationFailed(
                f"Data for {inst.symbol} starts {first_bar or 'never'}, after the requested start {run.start_date}; "
                "shorten the window or choose another instrument"
            )

    ppy = calendars.sessions_per_year(exchange, run.start_date, run.end_date)
    settings = BacktestSettings(
        initial_capital=float(run.initial_capital),
        costs=CostModel(float(cfg["fee_bps"]), float(cfg["min_fee"]), float(cfg["slippage_bps"])),
        sizing_method=scfg["sizing_method"],
        position_fraction=scfg["position_fraction"] or 1.0,
        max_exposure=scfg["max_exposure"] or 1.0,
        stop_loss_pct=scfg.get("stop_loss_pct"),
        take_profit_pct=scfg.get("take_profit_pct"),
        periods_per_year=ppy,
        rf_annual=float(cfg.get("rf_annual", 0.0)),
    )
    if ctx:
        ctx.progress(0.65, "Simulating")
    res = run_backtest(bars, signals, settings, run.start_date, run.end_date)

    # Benchmark (buy & hold, no costs) on the same sessions.
    eq = res.equity
    bench_metrics = None
    bench_curve = None
    if run.benchmark_instrument_id:
        binst = md.get_instrument(db, run.benchmark_instrument_id)
        try:
            bdf = md.require_bars(db, binst, run.start_date - timedelta(days=10), run.end_date, min_rows=20)
            bench_curve = benchmark_curve(bdf, eq.index, float(run.initial_capital))
            b = bench_curve.dropna()
            brets = b.pct_change().dropna()
            byears = perf.years_between(b.index[0].date(), b.index[-1].date())
            bc = perf.cagr(float(b.iloc[0]), float(b.iloc[-1]), byears)
            beta, alpha = perf.beta_alpha(eq["equity"].pct_change().dropna(), brets, ppy)
            bench_metrics = {
                "instrument_id": binst.id,
                "symbol": binst.symbol,
                "total_return": perf.total_return(b),
                "cagr": bc,
                "annualized_volatility": perf.annualized_volatility(brets, ppy),
                "sharpe": perf.sharpe_ratio(brets, ppy, settings.rf_annual),
                "max_drawdown": perf.max_drawdown(b),
                "strategy_beta": beta,
                "strategy_alpha_annualized": alpha,
            }
            bench_metrics = {k: perf.finite_or_none(v) if isinstance(v, float) else v for k, v in bench_metrics.items()}
            if res.metrics.get("total_return") is not None and bench_metrics.get("total_return") is not None:
                res.metrics["excess_return_vs_benchmark"] = res.metrics["total_return"] - bench_metrics["total_return"]
        except Exception as e:  # benchmark failure must not hide strategy results; it is disclosed instead
            bench_metrics = {"error": f"Benchmark unavailable: {getattr(e, 'message', str(e))}"}

    curve = []
    bdd = perf.drawdown_series(bench_curve.ffill()) if bench_curve is not None else None
    for d, row in eq.iterrows():
        curve.append(
            {
                "date": d.date().isoformat(),
                "equity": round(float(row["equity"]), 4),
                "cash": round(float(row["cash"]), 4),
                "exposure": round(float(row["gross_exposure"]), 6),
                "drawdown": round(float(row["drawdown"]), 6),
                "benchmark": round(float(bench_curve.loc[d]), 4) if bench_curve is not None and pd.notna(bench_curve.loc[d]) else None,
                "benchmark_drawdown": round(float(bdd.loc[d]), 6) if bdd is not None and pd.notna(bdd.loc[d]) else None,
            }
        )

    db.query(BacktestTrade).filter(BacktestTrade.backtest_run_id == run.id).delete()
    for f in res.fills:
        db.add(
            BacktestTrade(
                backtest_run_id=run.id,
                instrument_id=f.instrument_id,
                side=f.side,
                signal_date=f.signal_date,
                executed_date=f.executed_date,
                reference_price=_dec(f.reference_price),
                execution_price=_dec(f.execution_price),
                quantity=_dec(f.quantity),
                notional=_dec(f.notional),
                fees=_dec(f.fees),
                slippage_cost=_dec(f.slippage_cost),
                realized_pnl=_dec(f.realized_pnl),
                cash_after=_dec(f.cash_after),
                position_after=_dec(f.position_after),
                reason=f.reason,
            )
        )
    run.metrics = res.metrics
    run.benchmark_metrics = bench_metrics
    run.equity_curve = curve
    run.round_trips = [{k: perf.finite_or_none(v) if isinstance(v, float) else v for k, v in rt.items()} for rt in res.round_trips]
    data_ref["open_positions_at_end"] = {str(k): v for k, v in res.open_positions.items()}
    run.data_reference = data_ref
    run.assumptions = assumptions_for(run, settings, exchange)


def assumptions_for(run: BacktestRun, s: BacktestSettings, exchange: str) -> dict:
    return {
        "execution": "Signals at session close t; orders fill at the next session's open (t+1). No same-bar fills.",
        "price_basis": "Total-return adjusted OHLC (provider adj_close/close factor applied to all prices) for signals and fills.",
        "dividends": "Embedded in the adjusted price series; no separate cash dividends (avoids double counting).",
        "slippage": f"{s.costs.slippage_bps} bps adverse to the open price on every fill",
        "fees": f"max({s.costs.min_fee}, {s.costs.fee_bps} bps × notional) per fill",
        "sizing": f"{s.sizing_method}; max gross exposure {s.max_exposure:.0%}; whole shares; no leverage or shorting",
        "stops": "Stop-loss / take-profit evaluated on closes; exit at next open" if (s.stop_loss_pct or s.take_profit_pct) else "none",
        "annualization": f"{s.periods_per_year} sessions/year measured from the {calendars.calendar_code(exchange)} exchange calendar",
        "risk_free_rate_annual": s.rf_annual,
        "end_of_test": "Open positions marked to market at final close; pending signals after the last bar are not executed.",
        "survivorship": "Instrument universe is user-selected from currently listed symbols; delisted securities are not included, so results can carry survivorship bias.",
        "currency": run.currency,
        "engine_version": ENGINE_VERSION,
    }


def get_owned(db: Session, user_id: int, run_id: int) -> BacktestRun:
    run = db.get(BacktestRun, run_id)
    if run is None or run.user_id != user_id:
        raise NotFoundError(f"Backtest {run_id} not found")
    return run


def list_runs(db: Session, user_id: int, limit: int, offset: int) -> list[BacktestRun]:
    return list(
        db.execute(
            select(BacktestRun).where(BacktestRun.user_id == user_id).order_by(BacktestRun.created_at.desc()).limit(limit).offset(offset)
        ).scalars()
    )
