"""Deterministic event-driven daily backtester.

Execution convention (documented in docs/backtesting-assumptions.md)
---------------------------------------------------------------------
1. Signals are computed at the close of session t using only bars <= t.
2. Orders generated at close t are executed at the **open of the next session t+1** for that instrument
   (next eligible bar). There is never a same-bar fill.
3. Prices: total-return adjusted OHLC (provider adjusted close / close factor applied to O, H, L, C) are used for
   both signal generation and execution, so signals and fills share one price basis and dividends are not
   double-counted (they are embedded in the adjustment; no separate cash dividends are credited).
4. Fills: BUY at open × (1 + slippage), SELL at open × (1 − slippage). Fees = max(min_fee, notional × fee_bps).
5. Whole shares only; buys are sized from equity at the signal close and capped by available cash
   (including fees). Cash never goes negative; no shorting; no leverage.
6. Sells are processed before buys on the same open so proceeds can fund new positions.
7. Stop-loss / take-profit are evaluated on closes (not intrabar) and exit at the next open. After a stop the
   strategy must reset (signal returns to flat) before re-entering.
8. Signals still pending after the final bar are not executed; open positions are marked to market at the final
   close (not liquidated).
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from app.quant import performance as perf

ENGINE_VERSION = "1.0.0"


@dataclass
class CostModel:
    fee_bps: float = 5.0
    min_fee: float = 0.0
    slippage_bps: float = 5.0

    def fee(self, notional: float) -> float:
        return max(self.min_fee, abs(notional) * self.fee_bps / 1e4)


@dataclass
class BacktestSettings:
    initial_capital: float
    costs: CostModel = field(default_factory=CostModel)
    sizing_method: str = "equal_weight"  # equal_weight | fixed_fraction
    position_fraction: float = 1.0  # used by fixed_fraction
    max_exposure: float = 1.0  # max gross exposure as fraction of equity
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    periods_per_year: float = 252.0
    rf_annual: float = 0.0


@dataclass
class Fill:
    instrument_id: int
    side: str
    signal_date: date
    executed_date: date
    reference_price: float
    execution_price: float
    quantity: float
    notional: float
    fees: float
    slippage_cost: float
    realized_pnl: float | None
    cash_after: float
    position_after: float
    reason: str


@dataclass
class BacktestResult:
    equity: pd.DataFrame  # index session_date: equity, cash, gross_exposure, drawdown
    fills: list[Fill]
    round_trips: list[dict]
    metrics: dict
    open_positions: dict[int, float]


def data_fingerprint(df: pd.DataFrame) -> str:
    cols = ["adj_open", "adj_high", "adj_low", "adj_close", "volume"]
    arr = np.round(df[cols].to_numpy(dtype=float), 6)
    h = hashlib.sha256()
    h.update(np.asarray([d.toordinal() for d in pd.DatetimeIndex(df.index).date], dtype=np.int64).tobytes())
    h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()


def run_backtest(
    bars: dict[int, pd.DataFrame],
    signals: dict[int, pd.Series],
    settings: BacktestSettings,
    start: date,
    end: date,
) -> BacktestResult:
    """Simulate. ``bars[i]`` must contain adj_open/adj_close; ``signals[i]`` desired state (0/1) aligned to bars."""
    if not bars:
        raise ValueError("no instruments supplied")
    ids = sorted(bars)
    n_inst = len(ids)
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    dates = sorted({d for i in ids for d in bars[i].index if start_ts <= d <= end_ts})
    if len(dates) < 2:
        raise ValueError("fewer than two sessions in the requested window")

    costs = settings.costs
    slip = costs.slippage_bps / 1e4
    if settings.sizing_method == "equal_weight":
        target_w = settings.max_exposure / n_inst
    else:
        target_w = min(settings.position_fraction, settings.max_exposure)

    opens = {i: bars[i]["adj_open"] for i in ids}
    closes = {i: bars[i]["adj_close"] for i in ids}
    sig = {i: signals[i].reindex(bars[i].index).fillna(0).astype(int) for i in ids}

    cash = float(settings.initial_capital)
    qty = dict.fromkeys(ids, 0.0)
    avg_cost = dict.fromkeys(ids, 0.0)  # per share incl. buy fees
    entry_date: dict[int, date | None] = dict.fromkeys(ids)
    last_close = dict.fromkeys(ids, float("nan"))
    armed = dict.fromkeys(ids, True)
    pending: dict[int, tuple[str, date, str, float]] = {}  # id -> (side, signal_date, reason, equity_at_signal)

    fills: list[Fill] = []
    round_trips: list[dict] = []
    rows = []
    in_market_sessions = 0

    for d in dates:
        dd = d.date()
        # 1) Execute orders from the previous close at this session's open (sells first).
        for side_pass in ("SELL", "BUY"):
            for i in ids:
                order = pending.get(i)
                if order is None or order[0] != side_pass or d not in opens[i].index:
                    continue
                o = float(opens[i].loc[d])
                if not math.isfinite(o) or o <= 0:
                    continue  # cannot trade on an invalid bar; order waits for the next eligible bar
                side, sig_date, reason, eq_sig = order
                if side == "SELL" and qty[i] > 0:
                    px = o * (1 - slip)
                    q = qty[i]
                    notional = px * q
                    fee = costs.fee(notional)
                    pnl = (px - avg_cost[i]) * q - fee
                    cash += notional - fee
                    round_trips.append(
                        {
                            "instrument_id": i,
                            "entry_date": entry_date[i].isoformat() if entry_date[i] else None,
                            "exit_date": dd.isoformat(),
                            "quantity": q,
                            "entry_price": avg_cost[i],
                            "exit_price": px,
                            "pnl": pnl,
                            "return": pnl / (avg_cost[i] * q) if avg_cost[i] > 0 else float("nan"),
                        }
                    )
                    qty[i], avg_cost[i], entry_date[i] = 0.0, 0.0, None
                    fills.append(Fill(i, "SELL", sig_date, dd, o, px, q, notional, fee, (o - px) * q, pnl, cash, 0.0, reason))
                elif side == "BUY" and qty[i] == 0:
                    px = o * (1 + slip)
                    budget = min(eq_sig * target_w, cash)
                    per_share = px * (1 + costs.fee_bps / 1e4)
                    q = math.floor(max(budget - costs.min_fee, 0) / per_share) if per_share > 0 else 0
                    # Re-check with the exact fee (min fee may bind).
                    while q > 0 and px * q + costs.fee(px * q) > cash + 1e-9:
                        q -= 1
                    if q > 0:
                        notional = px * q
                        fee = costs.fee(notional)
                        cash -= notional + fee
                        qty[i], avg_cost[i], entry_date[i] = float(q), (notional + fee) / q, dd
                        fills.append(Fill(i, "BUY", sig_date, dd, o, px, float(q), notional, fee, (px - o) * q, None, cash, float(q), reason))
                pending.pop(i, None)

        # 2) Mark to market at the close.
        gross = 0.0
        for i in ids:
            if d in closes[i].index and math.isfinite(float(closes[i].loc[d])):
                last_close[i] = float(closes[i].loc[d])
            if qty[i] > 0 and math.isfinite(last_close[i]):
                gross += qty[i] * last_close[i]
        equity = cash + gross
        if gross > 0:
            in_market_sessions += 1
        rows.append((d, equity, cash, gross / equity if equity > 0 else 0.0))

        # 3) Decide orders for the next open using information up to this close.
        if d == dates[-1]:
            break
        for i in ids:
            if d not in sig[i].index:
                continue
            want = int(sig[i].loc[d])
            if want == 0:
                armed[i] = True
            holding = qty[i] > 0
            if holding:
                c = last_close[i]
                entry_px = avg_cost[i]
                if settings.stop_loss_pct and c <= entry_px * (1 - settings.stop_loss_pct):
                    pending[i] = ("SELL", dd, "stop_loss", equity)
                    armed[i] = False
                    continue
                if settings.take_profit_pct and c >= entry_px * (1 + settings.take_profit_pct):
                    pending[i] = ("SELL", dd, "take_profit", equity)
                    armed[i] = False
                    continue
                if want == 0:
                    pending[i] = ("SELL", dd, "signal_exit", equity)
            elif want == 1 and armed[i]:
                pending[i] = ("BUY", dd, "signal_entry", equity)

    eq = pd.DataFrame(rows, columns=["session_date", "equity", "cash", "gross_exposure"]).set_index("session_date")
    eq["drawdown"] = perf.drawdown_series(eq["equity"])
    metrics = compute_metrics(eq, fills, round_trips, settings, in_market_sessions)
    return BacktestResult(eq, fills, round_trips, metrics, {i: q for i, q in qty.items() if q > 0})


def compute_metrics(eq: pd.DataFrame, fills: list[Fill], round_trips: list[dict], s: BacktestSettings, in_market: int) -> dict:
    equity = eq["equity"]
    rets = equity.pct_change().dropna()
    start_d, end_d = eq.index[0].date(), eq.index[-1].date()
    years = perf.years_between(start_d, end_d)
    c = perf.cagr(float(equity.iloc[0]), float(equity.iloc[-1]), years)
    mdd = perf.max_drawdown(equity)
    traded = sum(f.notional for f in fills)
    avg_eq = float(equity.mean())
    ts = perf.trade_statistics([rt["pnl"] for rt in round_trips])
    out = {
        "initial_equity": float(s.initial_capital),
        "final_equity": float(equity.iloc[-1]),
        "total_return": perf.total_return(equity),
        "cagr": c,
        "annualized_volatility": perf.annualized_volatility(rets, s.periods_per_year),
        "sharpe": perf.sharpe_ratio(rets, s.periods_per_year, s.rf_annual),
        "sortino": perf.sortino_ratio(rets, s.periods_per_year, s.rf_annual),
        "max_drawdown": mdd,
        "max_drawdown_duration_sessions": perf.max_drawdown_duration(equity),
        "calmar": perf.calmar_ratio(c, mdd),
        "trade_count": len(fills),
        "total_fees": float(sum(f.fees for f in fills)),
        "total_slippage": float(sum(f.slippage_cost for f in fills)),
        "turnover_annualized": (traded / 2 / avg_eq / years) if years > 0 and avg_eq > 0 else float("nan"),
        "exposure_time": in_market / len(eq) if len(eq) else float("nan"),
        "average_gross_exposure": float(eq["gross_exposure"].mean()),
        "sessions": len(eq),
        "years": years,
        "periods_per_year": s.periods_per_year,
        **ts,
    }
    return {k: perf.finite_or_none(v) if isinstance(v, float) else v for k, v in out.items()}


def benchmark_curve(bench: pd.DataFrame, dates: pd.Index, initial_capital: float) -> pd.Series:
    """Buy-and-hold of the benchmark's adjusted close, aligned to the strategy's sessions (last value carried)."""
    px = bench["adj_close"].reindex(bench.index.union(dates)).ffill().reindex(dates)
    first = px.first_valid_index()
    if first is None:
        return pd.Series(index=dates, dtype=float)
    return initial_capital * px / float(px.loc[first])
