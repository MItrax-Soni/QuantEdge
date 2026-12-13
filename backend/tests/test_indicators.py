import numpy as np
import pandas as pd
import pytest

from app.indicators import core as ind


def s(vals):
    return pd.Series(vals, dtype=float)


def test_sma_hand_calculated_and_warmup():
    out = ind.sma(s([1, 2, 3, 4, 5]), 3)
    assert out.iloc[:2].isna().all()
    assert out.iloc[2:].tolist() == [2.0, 3.0, 4.0]


def test_ema_recursive_definition():
    x = s([10, 11, 12, 13, 14, 15])
    out = ind.ema(x, 3)
    alpha = 2 / 4
    manual = [10.0]
    for v in x.iloc[1:]:
        manual.append(alpha * v + (1 - alpha) * manual[-1])
    assert out.iloc[:2].isna().all()
    np.testing.assert_allclose(out.iloc[2:].to_numpy(), manual[2:])


def test_rsi_extremes_and_known_value():
    up = s(range(1, 30))
    assert ind.rsi(up, 14).dropna().eq(100).all()
    down = s(range(30, 1, -1))
    assert ind.rsi(down, 14).dropna().eq(0).all()
    flat = s([5] * 20)
    assert ind.rsi(flat, 14).dropna().eq(50).all()
    # Hand case n=2: changes +1, -1 -> avg gain = avg loss -> RSI 50 at first valid point
    r = ind.rsi(s([10, 11, 10]), 2)
    assert np.isnan(r.iloc[1]) and r.iloc[2] == pytest.approx(50.0)


def test_rsi_first_valid_index_is_n():
    r = ind.rsi(s(np.linspace(1, 2, 40)), 14)
    assert r.iloc[:14].isna().all() and not np.isnan(r.iloc[14])


def test_macd_components_consistent():
    x = s(np.sin(np.linspace(0, 10, 120)) + 10)
    m = ind.macd(x, 12, 26, 9)
    np.testing.assert_allclose((m["macd"] - m["signal"]).dropna(), m["hist"].dropna())
    with pytest.raises(ValueError):
        ind.macd(x, 26, 12)


def test_bollinger_population_std():
    x = s([1, 2, 3, 4, 5])
    b = ind.bollinger(x, 5, 2)
    sd = np.std([1, 2, 3, 4, 5], ddof=0)
    assert b["middle"].iloc[-1] == pytest.approx(3)
    assert b["upper"].iloc[-1] == pytest.approx(3 + 2 * sd)
    assert b["pct_b"].iloc[-1] == pytest.approx((5 - (3 - 2 * sd)) / (4 * sd))


def test_atr_true_range():
    h, lo, c = s([10, 12, 11]), s([8, 9, 7]), s([9, 11, 8])
    tr = ind.true_range(h, lo, c)
    assert tr.tolist() == [2, 3, 4]
    a = ind.atr(h, lo, c, 2)
    assert np.isnan(a.iloc[0]) and a.iloc[1] == pytest.approx(2.5) and a.iloc[2] == pytest.approx(0.5 * 4 + 0.5 * 2.5)


def test_stochastic_and_obv():
    h, lo, c = s([10, 11, 12]), s([8, 9, 10]), s([9, 10, 12])
    st = ind.stochastic(h, lo, c, 3, 1)
    assert st["k"].iloc[2] == pytest.approx(100 * (12 - 8) / (12 - 8))
    assert ind.obv(s([1, 2, 1, 1]), s([10, 20, 30, 40])).tolist() == [0, 20, -10, -10]


def test_vwap_session_anchored():
    h = l = c = s([10, 20, 30, 40])
    v = s([1, 1, 1, 3])
    sess = pd.Series([1, 1, 2, 2])
    out = ind.vwap(h, l, c, v, sess)
    assert out.tolist() == [10, 15, 30, pytest.approx((30 + 120) / 4)]


def test_rolling_volatility_annualization():
    r = s(np.random.default_rng(0).normal(0, 0.01, 100))
    v = ind.rolling_volatility(r, 20, 250)
    assert v.iloc[-1] == pytest.approx(r.iloc[-20:].std(ddof=1) * np.sqrt(250))


@pytest.mark.parametrize("fn", [
    lambda x: ind.sma(x, 10), lambda x: ind.ema(x, 10), lambda x: ind.rsi(x, 14),
    lambda x: ind.macd(x)["hist"], lambda x: ind.bollinger(x, 20)["pct_b"],
])
def test_indicators_are_causal(fn):
    """Appending future data must not change any past indicator value (no look-ahead)."""
    x = s(100 + np.cumsum(np.random.default_rng(1).normal(0, 1, 300)))
    full = fn(x)
    part = fn(x.iloc[:200])
    pd.testing.assert_series_equal(full.iloc[:200], part, check_names=False)


def test_invalid_window():
    with pytest.raises(ValueError):
        ind.sma(s([1, 2]), 0)
