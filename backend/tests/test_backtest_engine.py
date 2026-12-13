from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.backtesting.engine import BacktestSettings, CostModel, run_backtest
from app.core.errors import ValidationFailed
from app.strategies.definitions import generate_signals, validate_params


def bars_from(opens, closes, start="2024-01-02"):
    idx = pd.bdate_range(start, periods=len(opens))
    df = pd.DataFrame({"adj_open": opens, "adj_close": closes, "adj_high": np.maximum(opens, closes), "adj_low": np.minimum(opens, closes),
                       "volume": 1000.0}, index=idx)
    return df


def test_signal_at_close_fills_next_open_with_costs():
    opens = [100, 101, 102, 103, 104]
    closes = [100.5, 101.5, 102.5, 103.5, 104.5]
    df = bars_from(opens, closes)
    sig = pd.Series([1, 1, 1, 1, 1], index=df.index)  # long from day 0's close
    s = BacktestSettings(initial_capital=10_000, costs=CostModel(fee_bps=10, min_fee=1, slippage_bps=20), periods_per_year=252)
    res = run_backtest({1: df}, {1: sig}, s, df.index[0].date(), df.index[-1].date())
    f = res.fills[0]
    assert f.signal_date == df.index[0].date()
    assert f.executed_date == df.index[1].date()  # next session, never same bar
    assert f.reference_price == 101
    assert f.execution_price == pytest.approx(101 * 1.002)
    expected_qty = int((10_000 - 1) // (101 * 1.002 * 1.001))
    assert f.quantity == expected_qty
    assert f.fees == pytest.approx(max(1, f.notional * 0.001))
    assert f.cash_after == pytest.approx(10_000 - f.notional - f.fees)
    assert res.equity["cash"].min() >= 0


def test_exit_and_realized_pnl_net_of_fees():
    df = bars_from([100, 100, 110, 120, 120], [100, 100, 110, 120, 120])
    sig = pd.Series([1, 1, 0, 0, 0], index=df.index)
    s = BacktestSettings(initial_capital=1_000, costs=CostModel(fee_bps=0, min_fee=0, slippage_bps=0))
    res = run_backtest({1: df}, {1: sig}, s, df.index[0].date(), df.index[-1].date())
    buy, sell = res.fills
    assert buy.executed_date == df.index[1].date() and sell.executed_date == df.index[3].date()
    assert sell.execution_price == 120 and buy.execution_price == 100
    assert sell.realized_pnl == pytest.approx((120 - 100) * buy.quantity)
    assert res.metrics["round_trips"] == 1 and res.metrics["win_rate"] == 1.0


def test_no_lookahead_future_changes_do_not_alter_past():
    rng = np.random.default_rng(0)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    df = bars_from(c * 0.999, c)
    params = validate_params("sma_crossover", {"fast": 10, "slow": 30})
    inp = df.rename(columns={"adj_open": "open", "adj_close": "close", "adj_high": "high", "adj_low": "low"})
    sig_full = generate_signals("sma_crossover", params, inp)
    altered = inp.copy()
    altered.iloc[300:, :] *= 1.5  # wild future
    sig_alt = generate_signals("sma_crossover", params, altered)
    pd.testing.assert_series_equal(sig_full.iloc[:300], sig_alt.iloc[:300])
    s = BacktestSettings(initial_capital=100_000)
    a = run_backtest({1: df}, {1: sig_full}, s, df.index[50].date(), df.index[299].date())
    df2 = df.copy()
    df2.iloc[300:, :] *= 1.5
    b = run_backtest({1: df2}, {1: sig_alt}, s, df.index[50].date(), df.index[299].date())
    assert a.metrics == b.metrics


def test_deterministic_reruns():
    rng = np.random.default_rng(1)
    c = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, 300)))
    df = bars_from(c, c)
    params = validate_params("rsi_mean_reversion", {})
    sig = generate_signals("rsi_mean_reversion", params, df.rename(columns={"adj_close": "close"}))
    s = BacktestSettings(initial_capital=50_000, costs=CostModel(5, 1, 5))
    r1 = run_backtest({1: df}, {1: sig}, s, df.index[0].date(), df.index[-1].date())
    r2 = run_backtest({1: df}, {1: sig}, s, df.index[0].date(), df.index[-1].date())
    assert r1.metrics == r2.metrics
    assert [f.__dict__ for f in r1.fills] == [f.__dict__ for f in r2.fills]


def test_stop_loss_exits_and_requires_reset():
    closes = [100, 100, 100, 80, 80, 80, 80]
    df = bars_from(closes, closes)
    sig = pd.Series([1] * 7, index=df.index)
    s = BacktestSettings(initial_capital=1000, costs=CostModel(0, 0, 0), stop_loss_pct=0.1)
    res = run_backtest({1: df}, {1: sig}, s, df.index[0].date(), df.index[-1].date())
    assert [f.side for f in res.fills] == ["BUY", "SELL"]
    assert res.fills[1].reason == "stop_loss"
    assert res.fills[1].executed_date == df.index[4].date()  # stop observed at close of day 3, exit next open


def test_equal_weight_multi_asset_respects_cash():
    rng = np.random.default_rng(2)
    bars, sigs = {}, {}
    for i in range(3):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 100)))
        bars[i] = bars_from(c, c)
        sigs[i] = pd.Series(1, index=bars[i].index)
    s = BacktestSettings(initial_capital=30_000, costs=CostModel(5, 0, 5), max_exposure=0.9)
    res = run_backtest(bars, sigs, s, bars[0].index[0].date(), bars[0].index[-1].date())
    assert len([f for f in res.fills if f.side == "BUY"]) == 3
    first_eq = 30_000
    for f in res.fills:
        assert f.notional <= first_eq * 0.3 + 1e-6
    assert res.equity["cash"].min() >= 0


def test_strategy_param_validation():
    with pytest.raises(ValidationFailed):
        validate_params("sma_crossover", {"fast": 50, "slow": 20})
    with pytest.raises(ValidationFailed):
        validate_params("sma_crossover", {"fast": 2.5})
    with pytest.raises(ValidationFailed):
        validate_params("nope", {})
    assert validate_params("momentum", {})["lookback"] == 126


def test_requires_two_sessions():
    df = bars_from([1], [1])
    with pytest.raises(ValueError):
        run_backtest({1: df}, {1: pd.Series([1], index=df.index)}, BacktestSettings(1000), date(2024, 1, 2), date(2024, 1, 2))
