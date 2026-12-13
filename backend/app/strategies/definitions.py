"""Strategy catalogue.

A strategy turns *information available at the close of bar t* into a desired long/flat state for each bar
(1 = long, 0 = flat). A signal is not an order: the backtesting / paper engines decide execution (next eligible
open), sizing, costs, stops and exposure limits.

All built-in strategies are long-only (no shorting in the MVP).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.core.errors import ValidationFailed
from app.indicators import core as ind


@dataclass(frozen=True)
class ParamSpec:
    kind: str  # "int" | "float"
    default: float
    minimum: float
    maximum: float
    description: str


@dataclass(frozen=True)
class StrategyDefinition:
    type: str
    name: str
    description: str
    entry_logic: str
    exit_logic: str
    params: dict[str, ParamSpec]
    generator: Callable[[pd.DataFrame, dict[str, Any]], pd.Series]
    constraints: list[Callable[[dict[str, Any]], str | None]] = field(default_factory=list)
    research_only: bool = False

    def warmup(self, params: dict[str, Any]) -> int:
        return int(max([v for k, v in params.items() if k in self.params and self.params[k].kind == "int"] or [1]))


def _state_machine(enter: pd.Series, exit_: pd.Series) -> pd.Series:
    """Stateful long/flat: go long on ``enter``, stay long until ``exit_``. NaN-safe (NaN → no action)."""
    enter_a, exit_a = enter.fillna(False).to_numpy(bool), exit_.fillna(False).to_numpy(bool)
    out = np.zeros(len(enter_a), dtype=np.int8)
    state = 0
    for i in range(len(out)):
        if state == 0 and enter_a[i]:
            state = 1
        elif state == 1 and exit_a[i]:
            state = 0
        out[i] = state
    return pd.Series(out, index=enter.index)


def _gt(a: pd.Series, b: pd.Series | float) -> pd.Series:
    res = (a > b).astype(np.int8)
    valid = a.notna() & (b.notna() if isinstance(b, pd.Series) else True)
    return res.where(valid, 0).astype(np.int8)


def _sma_cross(df: pd.DataFrame, p: dict) -> pd.Series:
    return _gt(ind.sma(df["close"], int(p["fast"])), ind.sma(df["close"], int(p["slow"])))


def _ema_cross(df: pd.DataFrame, p: dict) -> pd.Series:
    return _gt(ind.ema(df["close"], int(p["fast"])), ind.ema(df["close"], int(p["slow"])))


def _rsi_mr(df: pd.DataFrame, p: dict) -> pd.Series:
    r = ind.rsi(df["close"], int(p["period"]))
    return _state_machine(r < p["oversold"], r > p["exit_level"])


def _macd_mom(df: pd.DataFrame, p: dict) -> pd.Series:
    m = ind.macd(df["close"], int(p["fast"]), int(p["slow"]), int(p["signal"]))
    cond = m["macd"] > m["signal"]
    if p.get("require_positive_macd", 0) >= 1:
        cond &= m["macd"] > 0
    valid = m["signal"].notna()
    return cond.where(valid, False).astype(np.int8)


def _boll_mr(df: pd.DataFrame, p: dict) -> pd.Series:
    b = ind.bollinger(df["close"], int(p["period"]), float(p["k"]))
    return _state_machine(df["close"] < b["lower"], df["close"] >= b["middle"])


def _momentum(df: pd.DataFrame, p: dict) -> pd.Series:
    lb, skip = int(p["lookback"]), int(p["skip"])
    mom = df["close"].shift(skip) / df["close"].shift(skip + lb) - 1.0
    return _gt(mom, float(p["threshold"]))


def _fast_lt_slow(p: dict) -> str | None:
    return "fast period must be shorter than slow period" if p["fast"] >= p["slow"] else None


def _rsi_levels(p: dict) -> str | None:
    return "oversold level must be below the exit level" if p["oversold"] >= p["exit_level"] else None


CATALOG: dict[str, StrategyDefinition] = {
    d.type: d
    for d in [
        StrategyDefinition(
            "sma_crossover",
            "SMA Crossover",
            "Trend-following: long while the fast simple moving average is above the slow one.",
            "Fast SMA closes above slow SMA",
            "Fast SMA closes at or below slow SMA",
            {
                "fast": ParamSpec("int", 20, 2, 200, "Fast SMA period (sessions)"),
                "slow": ParamSpec("int", 50, 5, 400, "Slow SMA period (sessions)"),
            },
            _sma_cross,
            [_fast_lt_slow],
        ),
        StrategyDefinition(
            "ema_crossover",
            "EMA Crossover",
            "Trend-following with exponential moving averages (faster reaction than SMA).",
            "Fast EMA closes above slow EMA",
            "Fast EMA closes at or below slow EMA",
            {
                "fast": ParamSpec("int", 12, 2, 200, "Fast EMA period"),
                "slow": ParamSpec("int", 26, 5, 400, "Slow EMA period"),
            },
            _ema_cross,
            [_fast_lt_slow],
        ),
        StrategyDefinition(
            "rsi_mean_reversion",
            "RSI Mean Reversion",
            "Buys oversold conditions and exits once RSI recovers.",
            "RSI closes below the oversold level",
            "RSI closes above the exit level",
            {
                "period": ParamSpec("int", 14, 2, 100, "RSI lookback (Wilder)"),
                "oversold": ParamSpec("float", 30, 5, 50, "Entry threshold"),
                "exit_level": ParamSpec("float", 55, 30, 95, "Exit threshold"),
            },
            _rsi_mr,
            [_rsi_levels],
        ),
        StrategyDefinition(
            "macd_momentum",
            "MACD Momentum",
            "Long while the MACD line is above its signal line (optionally only when MACD > 0).",
            "MACD line above signal line",
            "MACD line at or below signal line",
            {
                "fast": ParamSpec("int", 12, 2, 100, "Fast EMA"),
                "slow": ParamSpec("int", 26, 5, 200, "Slow EMA"),
                "signal": ParamSpec("int", 9, 2, 50, "Signal EMA"),
                "require_positive_macd": ParamSpec("int", 0, 0, 1, "1 = also require MACD > 0"),
            },
            _macd_mom,
            [_fast_lt_slow],
        ),
        StrategyDefinition(
            "bollinger_mean_reversion",
            "Bollinger Mean Reversion",
            "Buys closes below the lower band and exits at the middle band.",
            "Close below lower Bollinger band",
            "Close at or above the middle band (SMA)",
            {
                "period": ParamSpec("int", 20, 5, 200, "Band lookback"),
                "k": ParamSpec("float", 2.0, 0.5, 4.0, "Band width in standard deviations"),
            },
            _boll_mr,
        ),
        StrategyDefinition(
            "momentum",
            "Time-Series Momentum",
            "Long while the trailing return over the lookback (optionally skipping recent sessions) exceeds a threshold.",
            "Trailing return > threshold",
            "Trailing return <= threshold",
            {
                "lookback": ParamSpec("int", 126, 5, 504, "Return lookback (sessions)"),
                "skip": ParamSpec("int", 0, 0, 42, "Most recent sessions to skip"),
                "threshold": ParamSpec("float", 0.0, -0.5, 0.5, "Minimum trailing return"),
            },
            _momentum,
        ),
    ]
}


def validate_params(strategy_type: str, params: dict[str, Any] | None) -> dict[str, Any]:
    d = CATALOG.get(strategy_type)
    if d is None:
        raise ValidationFailed(f"Unknown strategy type {strategy_type!r}", details={"allowed": sorted(CATALOG)})
    params = dict(params or {})
    unknown = set(params) - set(d.params)
    if unknown:
        raise ValidationFailed(f"Unknown parameter(s) for {strategy_type}: {sorted(unknown)}")
    out: dict[str, Any] = {}
    errors = []
    for name, spec in d.params.items():
        v = params.get(name, spec.default)
        try:
            v = int(v) if spec.kind == "int" else float(v)
            if spec.kind == "int" and float(params.get(name, spec.default)) != v:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"{name} must be {'an integer' if spec.kind == 'int' else 'a number'}")
            continue
        if not spec.minimum <= v <= spec.maximum:
            errors.append(f"{name} must be between {spec.minimum} and {spec.maximum}")
        out[name] = v
    if not errors:
        for c in d.constraints:
            msg = c(out)
            if msg:
                errors.append(msg)
    if errors:
        raise ValidationFailed("Invalid strategy parameters", details=errors)
    return out


def generate_signals(strategy_type: str, params: dict[str, Any], df: pd.DataFrame) -> pd.Series:
    """Desired position (0/1) per bar using data up to and including that bar's close."""
    d = CATALOG[strategy_type]
    sig = d.generator(df, params).astype(np.int8)
    return sig.reindex(df.index).fillna(0).astype(np.int8)
