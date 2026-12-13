"""Performance metrics. All inputs are *periodic simple returns* or an equity series at one frequency.

Conventions (see docs/financial-methodology.md):
* Standard deviation: sample (ddof=1).
* Annualization: ``periods_per_year`` must be supplied by the caller — for daily bars it is the exchange's
  measured sessions-per-year (``calendars.sessions_per_year``), not a blanket 252.
* Risk-free: annual rate converted to a periodic rate geometrically: (1 + rf)^(1/ppy) - 1.
* Sharpe = mean(r - rf_p) / std(r - rf_p) * sqrt(ppy).
* Sortino = mean(r - rf_p) / DD * sqrt(ppy), DD = sqrt(mean(min(r - rf_p, 0)^2)) over *all* periods
  (target = risk-free).
* CAGR uses elapsed calendar time: years = days / 365.25.
* Drawdown_t = equity_t / running_peak_t - 1; max drawdown is its minimum (a negative number).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd


def _clean(r: pd.Series | np.ndarray | Sequence[float]) -> np.ndarray:
    a = np.asarray(r, dtype=float)
    return a[np.isfinite(a)]


def periodic_rf(rf_annual: float, periods_per_year: float) -> float:
    return (1.0 + rf_annual) ** (1.0 / periods_per_year) - 1.0


def total_return(equity: pd.Series) -> float:
    e = equity.dropna()
    if len(e) < 2 or e.iloc[0] == 0:
        return float("nan")
    return float(e.iloc[-1] / e.iloc[0] - 1.0)


def years_between(start: date, end: date) -> float:
    return max((end - start).days, 0) / 365.25


def cagr(start_value: float, end_value: float, years: float) -> float:
    if years <= 0 or start_value <= 0:
        return float("nan")
    if end_value <= 0:
        return -1.0
    return float((end_value / start_value) ** (1.0 / years) - 1.0)


def annualized_volatility(returns, periods_per_year: float) -> float:
    a = _clean(returns)
    if len(a) < 2:
        return float("nan")
    return float(np.std(a, ddof=1) * math.sqrt(periods_per_year))


def sharpe_ratio(returns, periods_per_year: float, rf_annual: float = 0.0) -> float:
    a = _clean(returns)
    if len(a) < 2:
        return float("nan")
    ex = a - periodic_rf(rf_annual, periods_per_year)
    sd = np.std(ex, ddof=1)
    if sd == 0:
        return float("nan")
    return float(np.mean(ex) / sd * math.sqrt(periods_per_year))


def downside_deviation(returns, periods_per_year: float, rf_annual: float = 0.0) -> float:
    a = _clean(returns)
    if len(a) == 0:
        return float("nan")
    ex = a - periodic_rf(rf_annual, periods_per_year)
    return float(math.sqrt(np.mean(np.minimum(ex, 0.0) ** 2)))


def sortino_ratio(returns, periods_per_year: float, rf_annual: float = 0.0) -> float:
    a = _clean(returns)
    if len(a) < 2:
        return float("nan")
    dd = downside_deviation(a, periods_per_year, rf_annual)
    if dd == 0 or not np.isfinite(dd):
        return float("nan")
    ex = a - periodic_rf(rf_annual, periods_per_year)
    return float(np.mean(ex) / dd * math.sqrt(periods_per_year))


def drawdown_series(equity: pd.Series) -> pd.Series:
    peak = equity.cummax()
    return equity / peak - 1.0


def max_drawdown(equity: pd.Series) -> float:
    e = equity.dropna()
    if e.empty:
        return float("nan")
    return float(drawdown_series(e).min())


def max_drawdown_duration(equity: pd.Series) -> int:
    """Longest number of periods spent below a prior peak."""
    dd = drawdown_series(equity.dropna()).to_numpy()
    longest = cur = 0
    for v in dd:
        cur = cur + 1 if v < 0 else 0
        longest = max(longest, cur)
    return int(longest)


def calmar_ratio(cagr_value: float, mdd: float) -> float:
    if not np.isfinite(cagr_value) or not np.isfinite(mdd) or mdd == 0:
        return float("nan")
    return float(cagr_value / abs(mdd))


def beta_alpha(returns: pd.Series, benchmark: pd.Series, periods_per_year: float) -> tuple[float, float]:
    """OLS beta of strategy returns on benchmark returns (aligned), alpha annualized arithmetically."""
    df = pd.concat([returns, benchmark], axis=1, join="inner").dropna()
    if len(df) < 3:
        return float("nan"), float("nan")
    x, y = df.iloc[:, 1].to_numpy(), df.iloc[:, 0].to_numpy()
    vx = np.var(x, ddof=1)
    if vx == 0:
        return float("nan"), float("nan")
    beta = float(np.cov(y, x, ddof=1)[0, 1] / vx)
    alpha = float((np.mean(y) - beta * np.mean(x)) * periods_per_year)
    return beta, alpha


def trade_statistics(round_trip_pnls: Sequence[float]) -> dict:
    p = np.asarray(list(round_trip_pnls), dtype=float)
    wins, losses = p[p > 0], p[p < 0]
    gross_win, gross_loss = float(wins.sum()), float(-losses.sum())
    return {
        "round_trips": int(len(p)),
        "win_rate": float(len(wins) / len(p)) if len(p) else float("nan"),
        "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else float("nan")),
        "average_win": float(wins.mean()) if len(wins) else float("nan"),
        "average_loss": float(losses.mean()) if len(losses) else float("nan"),
    }


def finite_or_none(x: float | None) -> float | None:
    if x is None:
        return None
    try:
        xf = float(x)
    except (TypeError, ValueError):
        return None
    return xf if math.isfinite(xf) else None
