"""Point-in-time feature engineering (feature set version ``f1``).

Every feature at session t is computed only from bars <= t (all rolling windows are trailing; no centering, no
back-fill). Targets look forward and are therefore built separately and never used as inputs.

Prices are total-return adjusted closes so corporate actions do not create artificial returns.
No calendar features are included: there is no documented justification for them in this feature set.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.indicators import core as ind

FEATURE_VERSION = "f1"

FEATURES = [
    "lag_ret_1", "lag_ret_2", "lag_ret_3", "lag_ret_4", "lag_ret_5",
    "ret_10", "ret_20", "ret_60",
    "vol_5", "vol_20", "vol_60",
    "close_sma20", "close_sma50", "sma20_sma50",
    "rsi_14", "macd_hist_norm", "bb_pct_b", "atr_norm",
    "volume_z", "mom_120",
    "bench_ret_1", "bench_ret_5", "bench_vol_20", "rel_strength_20",
]


def build_features(bars: pd.DataFrame, bench_close: pd.Series | None = None) -> pd.DataFrame:
    """``bars`` from ``market_data.service.load_bars``; ``bench_close`` adjusted benchmark close (any index)."""
    c = bars["adj_close"]
    h, lo = bars["adj_high"], bars["adj_low"]
    lr = np.log(c / c.shift(1))
    f = pd.DataFrame(index=bars.index)
    for k in range(1, 6):
        f[f"lag_ret_{k}"] = lr.shift(k - 1)
    for n in (10, 20, 60):
        f[f"ret_{n}"] = lr.rolling(n, min_periods=n).sum()
    for n in (5, 20, 60):
        f[f"vol_{n}"] = lr.rolling(n, min_periods=n).std(ddof=1)
    sma20, sma50 = ind.sma(c, 20), ind.sma(c, 50)
    f["close_sma20"] = c / sma20 - 1
    f["close_sma50"] = c / sma50 - 1
    f["sma20_sma50"] = sma20 / sma50 - 1
    f["rsi_14"] = ind.rsi(c, 14) / 100.0
    f["macd_hist_norm"] = ind.macd(c)["hist"] / c
    f["bb_pct_b"] = ind.bollinger(c, 20, 2.0)["pct_b"]
    f["atr_norm"] = ind.atr(h, lo, c, 14) / c
    vol = bars["volume"].replace(0, np.nan)
    f["volume_z"] = np.log(vol / vol.rolling(20, min_periods=20).mean())
    f["mom_120"] = c / c.shift(120) - 1
    if bench_close is not None and len(bench_close):
        b = bench_close.reindex(bench_close.index.union(bars.index)).ffill().reindex(bars.index)
        blr = np.log(b / b.shift(1))
        f["bench_ret_1"] = blr
        f["bench_ret_5"] = blr.rolling(5, min_periods=5).sum()
        f["bench_vol_20"] = blr.rolling(20, min_periods=20).std(ddof=1)
        f["rel_strength_20"] = f["ret_20"] - blr.rolling(20, min_periods=20).sum()
    else:
        for col in ("bench_ret_1", "bench_ret_5", "bench_vol_20", "rel_strength_20"):
            f[col] = 0.0
    return f[FEATURES].replace([np.inf, -np.inf], np.nan)


def build_targets(bars: pd.DataFrame, horizon: int, periods_per_year: float) -> pd.DataFrame:
    """Forward targets at t over sessions (t, t+h]: log return, direction, annualized realized volatility."""
    c = bars["adj_close"]
    lr = np.log(c / c.shift(1))
    fwd = np.log(c.shift(-horizon) / c)
    fwd_vol = lr[::-1].rolling(horizon, min_periods=horizon).std(ddof=1)[::-1].shift(-1) * np.sqrt(periods_per_year)
    out = pd.DataFrame({"return": fwd, "volatility": fwd_vol}, index=bars.index)
    out["direction"] = (fwd > 0).astype(float).where(fwd.notna())
    # Trailing realized vol (persistence baseline for the volatility target) — known at t.
    out["trailing_vol"] = lr.rolling(max(horizon, 5), min_periods=max(horizon, 5)).std(ddof=1) * np.sqrt(periods_per_year)
    lam = 0.94
    out["ewma_vol"] = np.sqrt((lr**2).ewm(alpha=1 - lam, adjust=False, min_periods=20).mean() * periods_per_year)
    return out
