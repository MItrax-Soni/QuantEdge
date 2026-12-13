import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from app.quant import performance as perf
from app.risk import measures as rm


def test_cagr_hand_case():
    # 100 -> 121 over exactly 2 years = 10% per year
    assert perf.cagr(100, 121, 2.0) == pytest.approx(0.10)
    assert math.isnan(perf.cagr(100, 121, 0))
    assert perf.cagr(100, 0, 1) == -1.0


def test_sharpe_hand_case():
    r = np.array([0.01, -0.005, 0.02, 0.0])
    expected = r.mean() / r.std(ddof=1) * math.sqrt(252)
    assert perf.sharpe_ratio(r, 252) == pytest.approx(expected)


def test_sharpe_uses_geometric_periodic_rf():
    r = np.array([0.01, -0.005, 0.02, 0.0])
    rf_p = (1.05) ** (1 / 252) - 1
    ex = r - rf_p
    assert perf.sharpe_ratio(r, 252, 0.05) == pytest.approx(ex.mean() / ex.std(ddof=1) * math.sqrt(252))


def test_sortino_full_sample_downside_deviation():
    r = np.array([0.02, -0.01, 0.03, -0.02])
    dd = math.sqrt(np.mean(np.minimum(r, 0) ** 2))
    assert perf.sortino_ratio(r, 252) == pytest.approx(r.mean() / dd * math.sqrt(252))


def test_drawdown_and_duration():
    eq = pd.Series([100, 120, 90, 95, 130, 100])
    assert perf.max_drawdown(eq) == pytest.approx(90 / 120 - 1)
    assert perf.max_drawdown_duration(eq) == 2
    assert perf.calmar_ratio(0.1, -0.25) == pytest.approx(0.4)


def test_volatility_annualization_factor_is_explicit():
    r = np.array([0.01, -0.01, 0.02, -0.02])
    assert perf.annualized_volatility(r, 246.4) == pytest.approx(r.std(ddof=1) * math.sqrt(246.4))


def test_trade_statistics():
    st = perf.trade_statistics([100, -50, 200, -25])
    assert st["win_rate"] == 0.5
    assert st["profit_factor"] == pytest.approx(300 / 75)
    assert st["average_win"] == 150 and st["average_loss"] == -37.5


def test_beta():
    rng = np.random.default_rng(3)
    b = pd.Series(rng.normal(0, 0.01, 500))
    r = 1.5 * b + pd.Series(rng.normal(0, 0.001, 500))
    beta, _ = perf.beta_alpha(r, b, 252)
    assert beta == pytest.approx(1.5, abs=0.02)


# ---------------------------------------------------------------- risk measures
def test_historical_var_and_cvar_reference():
    r = np.linspace(-0.10, 0.09, 20)  # losses = 0.10 .. -0.09
    losses = -r
    var = rm.historical_var(r, 0.95)
    assert var == pytest.approx(np.quantile(losses, 0.95))
    cvar = rm.historical_cvar(r, 0.95)
    assert cvar == pytest.approx(losses[losses >= var].mean())
    assert cvar >= var


def test_parametric_normal_formula():
    rng = np.random.default_rng(5)
    r = rng.normal(0.001, 0.02, 2000)
    var, es = rm.parametric_var_normal(r, 0.99, 1)
    mu, sd = r.mean(), r.std(ddof=1)
    z = stats.norm.ppf(0.99)
    assert var == pytest.approx(-mu + z * sd)
    assert es == pytest.approx(-mu + sd * stats.norm.pdf(z) / 0.01)
    var10, _ = rm.parametric_var_normal(r, 0.99, 10)
    assert var10 == pytest.approx(-10 * mu + z * sd * math.sqrt(10))


def test_student_t_tail_heavier_than_normal_for_fat_tails():
    rng = np.random.default_rng(9)
    r = stats.t.rvs(3, size=5000, random_state=rng) * 0.01
    tv, tes, df = rm.parametric_var_student_t(r, 0.99)
    nv, nes = rm.parametric_var_normal(r, 0.99)
    assert df < 10 and tes > nes


def test_multiday_horizon_compounds_overlapping():
    r = np.array([0.1, 0.1, -0.5, 0.2])
    h = rm.horizon_returns(r, 2)
    np.testing.assert_allclose(h, [1.1 * 1.1 - 1, 1.1 * 0.5 - 1, 0.5 * 1.2 - 1])


def test_var_confidence_validation():
    with pytest.raises(ValueError):
        rm.historical_var(np.zeros(20), 1.2)


def test_concentration():
    c = rm.concentration({"a": 0.5, "b": 0.5})
    assert c["hhi"] == 0.5 and c["effective_n"] == 2
