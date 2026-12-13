# Financial methodology

All financial computation happens in the **backend**. The front end formats numbers and never derives a metric itself. Each section names the module that implements it, and each formula below is the one in that code.

Notation:

- `r_t`: periodic simple return.
- `ppy`: periods per year.
- `rf`: annual risk-free rate.
- `c`: confidence level.
- `h`: holding period in sessions.

## Prices and returns

- **Price basis.** Analytics use total-return adjusted closes (see [data-sources.md](data-sources.md#adjustment-basis)). Paper trading uses unadjusted traded prices.
- **Simple return:** `r_t = P_t / P_{t−1} − 1`. **Log return:** `ln(P_t / P_{t−1})`. ML features use log returns; performance and risk use simple returns.
- **Alignment.** Multi-asset analyses use the **intersection** of session dates. Assets must share one currency and one exchange calendar, so Indian and US assets are never combined in one return matrix.

## Annualization

`ppy` is the **measured** average number of sessions per calendar year on the exchange calendar (`calendars.sessions_per_year`). It is measured over the analysis window when that window spans a year or more. Otherwise it uses the trailing five complete years.

It is roughly 248–250 for XBOM and 252 for XNYS. A blanket 252 is used only as a fallback when the calendar is unavailable.

| Quantity | Formula |
|---|---|
| Periodic risk-free rate | `rf_p = (1 + rf)^(1/ppy) − 1` (geometric) |
| Annualized volatility | `std(r, ddof=1) × √ppy` |
| Annualized mean (optimizer) | `mean(r) × ppy` |
| Annualized covariance | `cov(r, ddof=1) × ppy` |

## Performance metrics (`app/quant/performance.py`)

| Metric | Definition |
|---|---|
| Total return | `E_T / E_0 − 1` |
| CAGR | `(E_T / E_0)^(1/years) − 1`, with `years = calendar days / 365.25` |
| Sharpe ratio | `mean(r − rf_p) / std(r − rf_p, ddof=1) × √ppy` |
| Downside deviation | `√mean(min(r − rf_p, 0)²)` over **all** periods (target = risk-free), × √ppy |
| Sortino ratio | `mean(r − rf_p) / DD × √ppy` |
| Drawdown | `DD_t = E_t / max_{s≤t} E_s − 1` |
| Maximum drawdown | `min_t DD_t` (reported as a negative number) |
| Max drawdown duration | Longest run of consecutive periods below a prior peak |
| Calmar ratio | `CAGR / |max drawdown|` |
| Beta | `cov(r, r_b) / var(r_b)` (OLS, sample moments, aligned dates) |
| Alpha (annualized) | `(mean(r) − β·mean(r_b)) × ppy`, an arithmetic, Jensen-style intercept with no risk-free adjustment |
| Win rate | Winning round trips / all round trips |
| Profit factor | Gross profit / gross loss (∞ when there are no losses; undefined with no trades) |
| Exposure time | Fraction of sessions with a non-zero position |
| Average gross exposure | Mean of (market value of positions / equity) |
| Annualized turnover | (Σ traded notional / 2) / average equity / years |

Non-finite results (for example, the Sharpe ratio of a constant series) are returned as `null` and shown as "—". They are never shown as 0.

## Technical indicators (`app/indicators/core.py`)

Every window is **trailing**: there is no centering and no back-fill. Values during the warm-up period are `null`.

| Indicator | Definition |
|---|---|
| SMA(n) | Arithmetic mean of the last n closes |
| EMA(n) | `ewm(span=n, adjust=False)` (α = 2/(n+1)) |
| RSI(n) | Wilder smoothing (α = 1/n) of gains and losses. 100 when there are no losses, 50 when the price is flat |
| MACD(f, s, sig) | `EMA_f − EMA_s`; signal = EMA_sig of MACD; histogram = MACD − signal |
| Bollinger(n, k) | SMA_n ± k × **population** std (ddof=0, the convention used by charting platforms); `%b` and bandwidth |
| ATR(n) | Wilder smoothing of the true range `max(H−L, |H−C₋₁|, |L−C₋₁|)` |
| Stochastic(k, d) | `%K = 100 × (C − LL_k)/(HH_k − LL_k)`; `%D = SMA_d(%K)` |
| OBV | Cumulative `sign(ΔC) × volume`, starting at 0 |
| VWAP | Session-anchored `Σ(typical × vol) / Σ vol`, typical = (H+L+C)/3. Intraday bars only |
| Rolling volatility(n) | Rolling std (ddof=1) of returns × √ppy |

## Portfolio construction (`app/portfolio/optimizer.py`)

- **Inputs.** Daily simple returns over a lookback of 180–3650 calendar days (default 1095), aligned on common sessions.
- **Expected returns.** Historical mean × ppy. Optionally, they are shrunk 50% toward the cross-sectional mean to reduce estimation error, which is very large for means.
- **Covariance.** Either the sample covariance, or **Ledoit–Wolf** shrinkage (scikit-learn), × ppy.
- **Objectives.** All are long-only and subject to `Σw = 1` and `min ≤ w_i ≤ max`:
  - Equal weight `1/n` (rejected if it violates the supplied bounds).
  - Minimum variance: `min wᵀΣw`.
  - Maximum Sharpe: `max (wᵀμ − rf) / √(wᵀΣw)`.
  - Mean–variance: `max wᵀμ − (λ/2) wᵀΣw`, with risk aversion `λ` (default 3).
- **Solver.** SLSQP from several deterministic starting points. The best feasible solution is kept and validated (sum, bounds). Infeasible bounds, such as `max × n < 1`, are rejected with a clear message.
- **Efficient frontier.** Minimum variance subject to target returns, spaced between the min-variance return and the maximum attainable return.
- **Estimation risk.** A seeded i.i.d. bootstrap resamples return rows, re-estimates μ and Σ, and re-optimizes. The 5th–95th percentile of each weight is shown next to the point estimate. Wide ranges mean the allocation is fragile.
- **Interpretation.** Expected return, volatility and Sharpe are *ex-ante estimates from history*. They are not forecasts of realized results.

## Risk (`app/risk/measures.py`, `app/risk/service.py`)

**Sign convention.** VaR and CVaR are **positive loss fractions** of portfolio value (0.02 = a 2% loss). The loss is `L = −R`.

| Measure | Method |
|---|---|
| Historical VaR_c | Empirical c-quantile of losses (linear interpolation, Hyndman–Fan type 7) |
| Historical CVaR_c (expected shortfall) | Mean of losses ≥ VaR_c |
| Normal VaR / ES | `R_h ~ N(hμ, hσ²)`: `VaR = −hμ + z_c σ√h`, `ES = −hμ + σ√h · φ(z_c)/(1−c)` |
| Student-t VaR / ES | Location, scale and df fitted by MLE on 1-day returns (df floored at 2.05). Location × h, scale × √h. Closed-form t ES |

- **Multi-day historical measures** use *overlapping* compounded h-day returns. This gives more observations, but they are autocorrelated, which the UI discloses.
- **Parametric scaling** assumes i.i.d. returns. For Student-t it is an approximation, because sums of t variables are not t.
- **Minimum sample.** Historical and normal measures need at least 10 observations, and Student-t needs at least 30. Below that the result is `null`.
- **Portfolio returns.** Constant weights, rebalanced daily. With holdings (a paper account or a saved portfolio), weights are market values at the latest close. VaR in money = VaR fraction × portfolio value.
- **Risk contribution (Euler).** `RC_i = w_i (Σw)_i / (wᵀΣw)`. Contributions sum to 1 and show which positions drive variance.
- **Concentration.** Herfindahl index `HHI = Σw_i²`; effective number of positions = `1/HHI`; largest weight.
- **Beta** is measured against the market's default benchmark (NIFTY 50 or S&P 500). It is only reported when the benchmark has the same currency.
- **Thresholds.** The defaults can be edited per user in Settings:

  | Threshold | Default |
  |---|---|
  | 1-day 95% historical VaR | 3% |
  | Max drawdown | 20% |
  | Annualized volatility | 35% |
  | Largest position weight | 40% |

  A breach produces an alert on the Risk page. The VaR threshold is only checked when the analysis itself is at 95% and 1 day.

**VaR is not the maximum possible loss.** Under the model, losses exceed VaR with probability `1 − c`. All of these measures assume the past window is representative, and they understate risk in regime changes.

## Rounding and precision

- Analytics use float64 and are rounded only for display.
- Paper-trading money uses `Decimal`, rounded **half-even** to 6 dp at each step, then displayed at 2 dp.
- Percentages are shown to 2 dp; ratios to 2 dp.
- INR uses Indian digit grouping.
