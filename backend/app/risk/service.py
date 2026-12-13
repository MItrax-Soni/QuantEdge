"""Portfolio risk analysis on aligned daily returns with constant weights (daily rebalanced)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.indicators import core as ind
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.instrument_seed import default_benchmark
from app.models import Instrument
from app.quant import performance as perf
from app.risk import measures as rm

DEFAULT_THRESHOLDS = {"var_95_1d": 0.03, "max_drawdown": 0.20, "annualized_volatility": 0.35, "max_position_weight": 0.40}


def aligned_returns(db: Session, insts: list[Instrument], lookback_days: int) -> tuple[pd.DataFrame, float]:
    if len({i.currency for i in insts}) > 1:
        raise ValidationFailed("All assets must share one currency (no silent FX conversion)")
    if len({calendars.calendar_code(i.exchange) for i in insts}) > 1:
        raise ValidationFailed("All assets must trade on the same exchange calendar")
    start = date.today() - timedelta(days=lookback_days)
    closes = {}
    for inst in insts:
        df = md.require_bars(db, inst, start, None, min_rows=60)
        closes[str(inst.id)] = df["adj_close"]
    px = pd.concat(closes, axis=1, join="inner").dropna()
    if len(px) < 60:
        raise ValidationFailed(f"Only {len(px)} aligned sessions available; need at least 60")
    rets = px.pct_change().dropna()
    return rets, calendars.sessions_per_year(insts[0].exchange)


def analyze(
    db: Session,
    weights: dict[int, float],
    *,
    lookback_days: int = 730,
    confidence: float = 0.95,
    horizon: int = 1,
    benchmark_id: int | None = None,
    portfolio_value: float | None = None,
    thresholds: dict | None = None,
) -> dict:
    if not weights:
        raise ValidationFailed("No positions to analyze")
    if any(w < 0 for w in weights.values()):
        raise ValidationFailed("Short positions are not supported (long-only)")
    total = sum(weights.values())
    if total <= 0:
        raise ValidationFailed("Weights must sum to a positive number")
    weights = {k: v / total for k, v in weights.items()}
    insts = [md.get_instrument(db, i) for i in weights]
    rets, ppy = aligned_returns(db, insts, lookback_days)
    w = np.array([weights[int(c)] for c in rets.columns])
    port = pd.Series(rets.to_numpy() @ w, index=rets.index)
    equity = (1 + port).cumprod()

    hv, hc = rm.historical_var(port, confidence, horizon), rm.historical_cvar(port, confidence, horizon)
    nv, nes = rm.parametric_var_normal(port, confidence, horizon)
    tv, tes, tdf = rm.parametric_var_student_t(port, confidence, horizon)
    vol20 = ind.rolling_volatility(port, 20, ppy)
    vol60 = ind.rolling_volatility(port, 60, ppy)
    dd = perf.drawdown_series(equity)

    bench = md.get_instrument(db, benchmark_id) if benchmark_id else default_benchmark(db, insts[0].country)
    beta_info: dict = {}
    if bench is not None:
        if bench.currency != insts[0].currency:
            beta_info = {"error": "Benchmark currency differs from portfolio currency"}
        else:
            try:
                b = md.require_bars(db, bench, rets.index[0].date() - timedelta(days=10), None, min_rows=30)["adj_close"]
                br = b.reindex(b.index.union(rets.index)).ffill().reindex(rets.index).pct_change()
                beta, alpha = perf.beta_alpha(port, br, ppy)
                j = pd.concat([port, br], axis=1).dropna()
                beta_info = {"benchmark_id": bench.id, "symbol": bench.symbol, "beta": perf.finite_or_none(beta),
                             "alpha_annualized": perf.finite_or_none(alpha),
                             "correlation": perf.finite_or_none(j.iloc[:, 0].corr(j.iloc[:, 1])) if len(j) > 2 else None}
            except Exception as e:
                beta_info = {"error": getattr(e, "message", str(e))}

    sym = {str(i.id): i.symbol for i in insts}
    sectors: dict[str, float] = {}
    for i in insts:
        sectors[i.sector or "Unclassified"] = sectors.get(i.sector or "Unclassified", 0.0) + weights[i.id]
    conc = rm.concentration({str(k): v for k, v in weights.items()})
    corr = rets.corr()
    asset_stats = []
    for c in rets.columns:
        r = rets[c]
        asset_stats.append({
            "instrument_id": int(c), "symbol": sym[c], "weight": float(weights[int(c)]),
            "annualized_volatility": perf.finite_or_none(perf.annualized_volatility(r, ppy)),
            "historical_var": perf.finite_or_none(rm.historical_var(r, confidence, horizon)),
            # Component contribution to portfolio variance (Euler allocation).
            "risk_contribution": None,
        })
    cov = rets.cov().to_numpy()
    pv = float(w @ cov @ w)
    if pv > 0:
        rc = w * (cov @ w) / pv
        for k, a in enumerate(asset_stats):
            a["risk_contribution"] = float(rc[k])

    ann_vol = perf.annualized_volatility(port, ppy)
    mdd = perf.max_drawdown(equity)
    th = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    alerts = []

    def alert(metric: str, value: float | None, limit: float, label: str) -> None:
        if value is not None and np.isfinite(value) and value > limit:
            alerts.append({"metric": metric, "value": float(value), "threshold": float(limit), "message": f"{label} {value:.2%} exceeds threshold {limit:.2%}"})

    if confidence == 0.95 and horizon == 1:
        alert("var_95_1d", hv, th["var_95_1d"], "1-day 95% historical VaR")
    alert("max_drawdown", -mdd if np.isfinite(mdd) else None, th["max_drawdown"], "Maximum drawdown")
    alert("annualized_volatility", ann_vol, th["annualized_volatility"], "Annualized volatility")
    alert("max_position_weight", conc["max_weight"], th["max_position_weight"], "Largest position weight")

    f = perf.finite_or_none
    money = (lambda x: f(x * portfolio_value) if x is not None and np.isfinite(x) else None) if portfolio_value else (lambda x: None)
    return {
        "assumptions": {
            "return_frequency": "daily simple returns of total-return adjusted closes",
            "weights": "constant weights, rebalanced daily (positions valued at latest close when derived from holdings)",
            "lookback_sessions": int(len(rets)),
            "window": {"start": rets.index[0].date().isoformat(), "end": rets.index[-1].date().isoformat()},
            "confidence": confidence,
            "holding_period_sessions": horizon,
            "sign_convention": "VaR/CVaR are positive loss fractions of portfolio value",
            "multi_day_historical": "overlapping compounded returns" if horizon > 1 else None,
            "parametric_scaling": "mean × h, sigma × sqrt(h) (i.i.d. assumption)",
            "periods_per_year": ppy,
            "currency": insts[0].currency,
            "var_note": "VaR is not the maximum possible loss; losses exceed VaR with probability (1 − confidence) under the model.",
        },
        "portfolio_value": portfolio_value,
        "var": {
            "historical": f(hv), "parametric_normal": f(nv), "parametric_student_t": f(tv), "student_t_df": f(tdf),
            "historical_amount": money(hv), "parametric_normal_amount": money(nv),
        },
        "cvar": {"historical": f(hc), "parametric_normal": f(nes), "parametric_student_t": f(tes), "historical_amount": money(hc)},
        "volatility": {"annualized": f(ann_vol), "daily": f(float(port.std(ddof=1)))},
        "drawdown": {"max": f(mdd), "current": f(float(dd.iloc[-1])), "duration_sessions": perf.max_drawdown_duration(equity)},
        "beta": beta_info,
        "concentration": {k: f(v) for k, v in conc.items()},
        "exposure": {"gross": 1.0, "net": 1.0, "long": 1.0, "short": 0.0, "note": "long-only, fully invested weights"},
        "sector_exposure": [{"sector": k, "weight": v} for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])],
        "assets": asset_stats,
        "correlation": {"symbols": [sym[c] for c in corr.columns], "matrix": [[f(x) for x in row] for row in corr.to_numpy()]},
        "series": {
            "dates": [d.date().isoformat() for d in rets.index],
            "portfolio_return": [f(x) for x in port.to_numpy()],
            "rolling_vol_20": [f(x) for x in vol20.to_numpy()],
            "rolling_vol_60": [f(x) for x in vol60.to_numpy()],
            "drawdown": [f(x) for x in dd.to_numpy()],
        },
        "return_histogram": _histogram(port.to_numpy(), hv),
        "alerts": alerts,
        "thresholds": th,
    }


def _histogram(r: np.ndarray, var: float, bins: int = 40) -> list[dict]:
    r = r[np.isfinite(r)]
    if len(r) < 10:
        return []
    counts, edges = np.histogram(r, bins=bins)
    return [
        {"lo": float(a), "hi": float(b), "count": int(c), "beyond_var": bool(np.isfinite(var) and b <= -var)}
        for a, b, c in zip(edges[:-1], edges[1:], counts, strict=True)
    ]
