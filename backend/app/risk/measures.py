"""Value-at-Risk, Expected Shortfall and related risk measures.

Sign convention: VaR and CVaR are reported as **positive loss fractions** of portfolio value (0.02 = a 2% loss).
Loss L = -R where R is the simple return over the holding period.

* Historical VaR_c = empirical c-quantile of L (numpy "linear" interpolation, Hyndman–Fan type 7).
* Historical CVaR_c = mean of losses L >= VaR_c.
* Holding periods h > 1 for historical measures use *overlapping* compounded h-period returns
  (more observations, but autocorrelated — disclosed to users).
* Parametric normal: R_h ~ N(h·μ, h·σ²) (i.i.d. scaling). VaR = −hμ + z_c σ√h;
  ES = −hμ + σ√h · φ(z_c) / (1 − c).
* Parametric Student-t: location/scale/df fitted by MLE on 1-period returns, then location × h and scale × √h
  (an approximation — sums of t variables are not t). ES uses the closed form for the t distribution.

VaR is *not* the maximum possible loss: losses beyond VaR occur with probability (1 − c) by construction.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats


def horizon_returns(returns: pd.Series | np.ndarray, horizon: int) -> np.ndarray:
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if horizon <= 1:
        return r
    growth = np.log1p(r)
    if len(growth) < horizon:
        return np.array([])
    window = np.convolve(growth, np.ones(horizon), mode="valid")
    return np.expm1(window)


def _validate(confidence: float) -> None:
    if not 0.5 < confidence < 1.0:
        raise ValueError("confidence must be in (0.5, 1)")


def historical_var(returns, confidence: float = 0.95, horizon: int = 1) -> float:
    _validate(confidence)
    r = horizon_returns(returns, horizon)
    if len(r) < 10:
        return float("nan")
    return float(np.quantile(-r, confidence, method="linear"))


def historical_cvar(returns, confidence: float = 0.95, horizon: int = 1) -> float:
    _validate(confidence)
    r = horizon_returns(returns, horizon)
    if len(r) < 10:
        return float("nan")
    losses = -r
    var = np.quantile(losses, confidence, method="linear")
    tail = losses[losses >= var]
    return float(tail.mean()) if len(tail) else float(var)


def parametric_var_normal(returns, confidence: float = 0.95, horizon: int = 1) -> tuple[float, float]:
    """Returns (VaR, ES) under the normal assumption."""
    _validate(confidence)
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 10:
        return float("nan"), float("nan")
    mu, sd = float(np.mean(r)), float(np.std(r, ddof=1))
    z = stats.norm.ppf(confidence)
    mu_h, sd_h = mu * horizon, sd * math.sqrt(horizon)
    var = -mu_h + z * sd_h
    es = -mu_h + sd_h * stats.norm.pdf(z) / (1 - confidence)
    return float(var), float(es)


def parametric_var_student_t(returns, confidence: float = 0.95, horizon: int = 1) -> tuple[float, float, float]:
    """Returns (VaR, ES, fitted df) under a Student-t fitted by MLE."""
    _validate(confidence)
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30:
        return float("nan"), float("nan"), float("nan")
    df, loc, scale = stats.t.fit(r)
    df = max(df, 2.05)  # ES requires df > 1; keep variance finite
    loc_h, scale_h = loc * horizon, scale * math.sqrt(horizon)
    q = stats.t.ppf(confidence, df)
    var = -loc_h + scale_h * q
    es = -loc_h + scale_h * (stats.t.pdf(q, df) * (df + q**2) / (df - 1)) / (1 - confidence)
    return float(var), float(es), float(df)


def concentration(weights: dict[str, float]) -> dict:
    w = np.abs(np.asarray(list(weights.values()), dtype=float))
    if w.sum() == 0:
        return {"hhi": float("nan"), "effective_n": float("nan"), "max_weight": float("nan")}
    wn = w / w.sum()
    hhi = float(np.sum(wn**2))
    return {"hhi": hhi, "effective_n": 1.0 / hhi, "max_weight": float(wn.max())}
