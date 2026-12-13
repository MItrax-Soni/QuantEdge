"""Long-only portfolio construction on aligned daily returns.

Methodology (docs/financial-methodology.md):
* Returns: simple daily returns of total-return adjusted closes, aligned on the intersection of session dates.
* Expected returns (annual): historical mean × periods/year, optionally shrunk 50% toward the cross-sectional
  mean (reduces estimation error), or user supplied.
* Covariance (annual): sample (ddof=1) or Ledoit–Wolf shrinkage, × periods/year.
* Objectives: equal weight; minimum variance; maximum Sharpe (w'μ − rf)/σ_p; mean–variance
  max w'μ − (λ/2) w'Σw. All subject to Σw = 1 and per-asset bounds [min, max] (long-only).
* Optimizer: SLSQP from several deterministic starting points; result validated for feasibility.
* Estimation risk: i.i.d. bootstrap of return rows (seeded) re-estimating inputs and re-optimizing; reports the
  dispersion of each weight. Expected statistics are *ex-ante estimates*, not forecasts of realized results.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf

TOL = 1e-6


@dataclass
class Inputs:
    mu: np.ndarray
    cov: np.ndarray
    names: list[str]


def estimate(returns: pd.DataFrame, ppy: float, er_method: str, cov_method: str, user_mu: dict[str, float] | None = None) -> Inputs:
    R = returns.to_numpy(dtype=float)
    names = list(returns.columns)
    hist = R.mean(axis=0) * ppy
    if er_method == "historical_mean":
        mu = hist
    elif er_method == "shrunk_mean":
        mu = 0.5 * hist + 0.5 * hist.mean()
    elif er_method == "user":
        if not user_mu or set(user_mu) != set(names):
            raise ValueError("user expected returns must be supplied for every asset")
        mu = np.array([float(user_mu[n]) for n in names])
    else:
        raise ValueError(f"unknown expected-return method {er_method}")
    if cov_method == "sample":
        cov = np.cov(R, rowvar=False, ddof=1) * ppy
    elif cov_method == "ledoit_wolf":
        cov = LedoitWolf().fit(R).covariance_ * ppy
    else:
        raise ValueError(f"unknown covariance method {cov_method}")
    cov = np.atleast_2d(cov)
    return Inputs(mu=mu, cov=cov, names=names)


def portfolio_stats(w: np.ndarray, inp: Inputs, rf: float) -> dict:
    ret = float(w @ inp.mu)
    vol = float(np.sqrt(max(w @ inp.cov @ w, 0.0)))
    return {"expected_return": ret, "volatility": vol, "sharpe": (ret - rf) / vol if vol > 0 else None}


def check_bounds(n: int, bounds: list[tuple[float, float]]) -> None:
    lo, hi = sum(b[0] for b in bounds), sum(b[1] for b in bounds)
    if lo > 1 + TOL or hi < 1 - TOL:
        raise ValueError(f"Infeasible constraints: weights must sum to 1 but bounds allow [{lo:.3f}, {hi:.3f}]")
    for a, b in bounds:
        if a < 0 or b > 1 or a > b:
            raise ValueError("Each bound must satisfy 0 <= min <= max <= 1 (long-only)")


def _solve(objective, n: int, bounds, extra_constraints=()) -> np.ndarray:
    cons = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}, *extra_constraints]
    starts = [np.full(n, 1.0 / n)]
    rng = np.random.default_rng(7)
    starts += [rng.dirichlet(np.ones(n)) for _ in range(4)]
    best, best_val = None, np.inf
    for x0 in starts:
        x0 = np.clip(x0, [b[0] for b in bounds], [b[1] for b in bounds])
        res = minimize(objective, x0, method="SLSQP", bounds=bounds, constraints=cons, options={"maxiter": 500, "ftol": 1e-12})
        if res.success and res.fun < best_val:
            best, best_val = res.x, res.fun
    if best is None:
        raise ValueError("Optimizer did not converge for the given constraints")
    return validate_weights(best, bounds)


def validate_weights(w: np.ndarray, bounds) -> np.ndarray:
    w = np.where(np.abs(w) < 1e-10, 0.0, w)
    for i, (a, b) in enumerate(bounds):
        if w[i] < a - 1e-5 or w[i] > b + 1e-5:
            raise ValueError("Optimized weights violate bounds")
    w = np.clip(w, [b[0] for b in bounds], [b[1] for b in bounds])
    s = w.sum()
    if abs(s - 1) > 1e-4:
        raise ValueError("Optimized weights do not sum to 1")
    return w / s


def optimize(inp: Inputs, objective: str, bounds, rf: float = 0.0, risk_aversion: float = 3.0) -> np.ndarray:
    n = len(inp.mu)
    check_bounds(n, bounds)
    if objective == "equal_weight":
        w = np.full(n, 1.0 / n)
        if any(w[i] < bounds[i][0] - TOL or w[i] > bounds[i][1] + TOL for i in range(n)):
            raise ValueError("Equal weight violates the supplied bounds")
        return w
    if n == 1:
        return np.array([1.0])
    if objective == "min_variance":
        return _solve(lambda w: w @ inp.cov @ w, n, bounds)
    if objective == "max_sharpe":

        def neg_sharpe(w):
            v = np.sqrt(max(w @ inp.cov @ w, 1e-18))
            return -(w @ inp.mu - rf) / v

        return _solve(neg_sharpe, n, bounds)
    if objective == "mean_variance":
        return _solve(lambda w: -(w @ inp.mu - 0.5 * risk_aversion * (w @ inp.cov @ w)), n, bounds)
    raise ValueError(f"unknown objective {objective}")


def max_return_weights(mu: np.ndarray, bounds) -> np.ndarray:
    """Greedy LP solution for max w'μ under box bounds and Σw = 1."""
    w = np.array([b[0] for b in bounds], dtype=float)
    remaining = 1.0 - w.sum()
    for i in np.argsort(mu)[::-1]:
        add = min(bounds[i][1] - w[i], remaining)
        w[i] += add
        remaining -= add
        if remaining <= 1e-12:
            break
    return w


def efficient_frontier(inp: Inputs, bounds, points: int = 25) -> list[dict]:
    n = len(inp.mu)
    if n < 2:
        return []
    w_min = optimize(inp, "min_variance", bounds)
    r_lo = float(w_min @ inp.mu)
    r_hi = float(max_return_weights(inp.mu, bounds) @ inp.mu)
    if r_hi - r_lo < 1e-6:
        return [{"expected_return": r_lo, "volatility": float(np.sqrt(w_min @ inp.cov @ w_min))}]
    out = []
    for target in np.linspace(r_lo, r_hi, points):
        try:
            w = _solve(lambda w: w @ inp.cov @ w, n, bounds, ({"type": "eq", "fun": lambda w, t=target: w @ inp.mu - t},))
            out.append({"expected_return": float(target), "volatility": float(np.sqrt(w @ inp.cov @ w)), "weights": [float(x) for x in w]})
        except ValueError:
            continue
    return out


def bootstrap_weights(returns: pd.DataFrame, ppy: float, er_method: str, cov_method: str, objective: str, bounds, rf: float,
                      risk_aversion: float, draws: int = 60, seed: int = 11) -> dict:
    rng = np.random.default_rng(seed)
    R = returns.to_numpy()
    ws = []
    for _ in range(draws):
        idx = rng.integers(0, len(R), len(R))
        sample = pd.DataFrame(R[idx], columns=returns.columns)
        try:
            inp = estimate(sample, ppy, er_method if er_method != "user" else "historical_mean", cov_method)
            ws.append(optimize(inp, objective, bounds, rf, risk_aversion))
        except ValueError:
            continue
    if not ws:
        return {"draws": 0}
    W = np.array(ws)
    return {
        "draws": len(ws),
        "weight_mean": [float(x) for x in W.mean(axis=0)],
        "weight_std": [float(x) for x in W.std(axis=0, ddof=1)] if len(ws) > 1 else None,
        "weight_p05": [float(x) for x in np.quantile(W, 0.05, axis=0)],
        "weight_p95": [float(x) for x in np.quantile(W, 0.95, axis=0)],
    }
