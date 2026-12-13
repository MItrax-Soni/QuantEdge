"""Technical indicators — pure, causal (no future observations), pandas in / pandas out.

Conventions
-----------
* Every indicator is NaN during its warm-up period (``min_periods`` = lookback); values are never back-filled.
* Inputs with NaN propagate NaN through rolling windows that contain them.
* EMA uses ``alpha = 2 / (n + 1)`` with recursive (``adjust=False``) weighting, seeded from the first
  observation; outputs before ``n`` observations are masked to NaN.
* RSI and ATR use Wilder smoothing (``alpha = 1 / n``).
* Bollinger standard deviation is the population standard deviation (``ddof=0``), the conventional choice.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _check(n: int, name: str = "window") -> None:
    if not isinstance(n, int | np.integer) or n < 1:
        raise ValueError(f"{name} must be a positive integer, got {n!r}")


def sma(s: pd.Series, n: int) -> pd.Series:
    _check(n)
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    _check(n)
    out = s.ewm(span=n, adjust=False, min_periods=n).mean()
    return out


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI in [0, 100]. First valid value at index ``n`` (needs n price changes)."""
    _check(n)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    # Drop the first NaN diff so the warm-up counts n actual changes.
    avg_gain = _wilder(gain.iloc[1:], n).reindex(close.index)
    avg_loss = _wilder(loss.iloc[1:], n).reindex(close.index)
    rs = avg_gain / avg_loss
    out = 100.0 - 100.0 / (1.0 + rs)
    out = out.where(avg_loss != 0, 100.0)
    out = out.where(~((avg_loss == 0) & (avg_gain == 0)), 50.0)
    return out.where(avg_gain.notna() & avg_loss.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    _check(fast, "fast")
    _check(slow, "slow")
    _check(signal, "signal")
    if fast >= slow:
        raise ValueError("fast period must be shorter than slow period")
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    _check(n)
    if k <= 0:
        raise ValueError("k must be positive")
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    width = upper - lower
    pct_b = (close - lower) / width.replace(0, np.nan)
    return pd.DataFrame({"middle": mid, "upper": upper, "lower": lower, "pct_b": pct_b, "bandwidth": width / mid})


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1, skipna=True)
    tr.iloc[0] = high.iloc[0] - low.iloc[0] if len(tr) else np.nan
    return tr


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    _check(n)
    return _wilder(true_range(high, low, close), n)


def stochastic(high: pd.Series, low: pd.Series, close: pd.Series, k: int = 14, d: int = 3) -> pd.DataFrame:
    _check(k, "k")
    _check(d, "d")
    ll = low.rolling(k, min_periods=k).min()
    hh = high.rolling(k, min_periods=k).max()
    rng = (hh - ll).replace(0, np.nan)
    pk = 100.0 * (close - ll) / rng
    return pd.DataFrame({"k": pk, "d": pk.rolling(d, min_periods=d).mean()})


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """On-balance volume, starting at 0 on the first bar."""
    direction = np.sign(close.diff()).fillna(0.0)
    return (direction * volume.fillna(0.0)).cumsum()


def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, session: pd.Series) -> pd.Series:
    """Session-anchored VWAP for *intraday* bars; ``session`` labels which session each bar belongs to.

    Not meaningful on daily bars (QuantEdge only exposes it where intraday data exists).
    """
    typical = (high + low + close) / 3.0
    pv = (typical * volume).groupby(session).cumsum()
    vv = volume.groupby(session).cumsum().replace(0, np.nan)
    return pv / vv


def simple_returns(prices: pd.Series) -> pd.Series:
    return prices / prices.shift(1) - 1.0


def log_returns(prices: pd.Series) -> pd.Series:
    return np.log(prices / prices.shift(1))


def rolling_return(prices: pd.Series, n: int) -> pd.Series:
    _check(n)
    return prices / prices.shift(n) - 1.0


def rolling_volatility(returns: pd.Series, n: int, periods_per_year: float | None = None) -> pd.Series:
    """Rolling sample std (ddof=1) of returns; annualized by sqrt(periods_per_year) if supplied."""
    _check(n)
    vol = returns.rolling(n, min_periods=n).std(ddof=1)
    return vol * np.sqrt(periods_per_year) if periods_per_year else vol


INDICATOR_CATALOG = {
    "sma": {"params": {"n": 20}, "overlay": True},
    "ema": {"params": {"n": 20}, "overlay": True},
    "bollinger": {"params": {"n": 20, "k": 2.0}, "overlay": True},
    "rsi": {"params": {"n": 14}, "overlay": False},
    "macd": {"params": {"fast": 12, "slow": 26, "signal": 9}, "overlay": False},
    "atr": {"params": {"n": 14}, "overlay": False},
    "stochastic": {"params": {"k": 14, "d": 3}, "overlay": False},
    "obv": {"params": {}, "overlay": False},
    "volatility": {"params": {"n": 20}, "overlay": False},
}
