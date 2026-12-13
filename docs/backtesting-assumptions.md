# Backtesting assumptions

A backtest shows how a rule *would have* behaved on historical data, under the assumptions below. It is not evidence that the rule will work in the future. Every result page includes an **Assumptions** tab with the exact settings of that run, and a **Data & reproducibility** tab.

Engine: `app/backtesting/engine.py` (version `1.0.0`). Orchestration: `app/backtesting/service.py`.

## Strategies

All built-in strategies are **long-only** and produce a desired state of long (1) or flat (0) for each session. A signal is not an order: the engine decides execution, sizing, costs and stops.

| Strategy | Rule | Parameters (default, range) |
|---|---|---|
| SMA crossover | Long while SMA(fast) > SMA(slow) | fast 20 (2–200), slow 50 (5–400) |
| EMA crossover | Long while EMA(fast) > EMA(slow) | fast 12, slow 26 |
| RSI mean reversion | Enter when RSI < oversold; exit when RSI > exit level | period 14, oversold 30, exit 55 |
| MACD momentum | Long while MACD > signal (optionally only when MACD > 0) | 12 / 26 / 9, `require_positive_macd` 0 or 1 |
| Bollinger mean reversion | Enter on close < lower band; exit at the middle band | period 20, k 2.0 |
| Time-series momentum | Long while the trailing return over `lookback`, skipping the last `skip` sessions, exceeds `threshold` | lookback 126, skip 0, threshold 0.0 |

Strategies are **versioned**. Editing a strategy creates a new immutable version, and each backtest records the exact version it ran.

ML-assisted strategies are planned, not implemented.

## Execution convention

1. **No look-ahead.** Signals for session *t* are computed from bars ≤ *t* only, at the close.
2. **Next-open execution.** An order generated at close *t* fills at the **open of the next session** for that instrument. A same-bar fill never happens.
3. **One price basis.** Signals and fills both use **total-return adjusted OHLC**. Dividends are embedded in the adjustment, so no separate cash dividends are credited and nothing is double-counted.
4. **Slippage.** A BUY fills at `open × (1 + slippage)` and a SELL at `open × (1 − slippage)`. The default slippage is 5 bps and the range is 0–500.
5. **Fees.** Each fill pays `max(min_fee, notional × fee_bps / 10 000)`. Defaults are 5 bps and a minimum fee of 0.
6. **Whole shares only.** Buys are sized from equity at the signal close and capped by the cash available, including fees. Cash never goes negative.
7. **No shorting, no leverage, no margin.**
8. **Sells before buys** on the same open, so sale proceeds can fund new positions.
9. **Stops.**
   - Stop-loss and take-profit are evaluated on **closes**, not intrabar, and exit at the next open.
   - After a stop, the strategy must go flat before it can re-enter. This prevents immediate re-entry on a still-active signal.
10. **End of test.**
    - Signals still pending after the last bar are not executed.
    - Open positions are **marked to market** at the final close and are not liquidated.
    - Round-trip statistics include only closed trades.

## Sizing

| Method | Target weight per instrument |
|---|---|
| `equal_weight` (default) | `max_exposure / number_of_instruments` |
| `fixed_fraction` | `min(position_fraction, max_exposure)` |

`max_exposure` (default 100%) caps gross exposure as a fraction of equity. Positions are sized when entered and are not rebalanced while held.

## Data

- **Range.** Data loads from the start date minus a warm-up period: the strategy's longest lookback, plus `skip`, plus 5 sessions. It is converted to calendar days as sessions × 1.6 + 15, which leaves a margin for holidays. Indicators are therefore fully formed on the first tested session.
- **Coverage check.** If an instrument's data starts more than 10 days after the requested start, the run is **rejected** with an explanation. It is never silently shortened.
- **Single currency.** All instruments, and the benchmark, must share the run's currency. A mismatch is rejected; there is no FX conversion.
- **Tradable instruments.** Indices cannot be traded in a backtest; they can only serve as the benchmark.
- **Benchmark failures.** If benchmark data cannot be loaded, the strategy results are still shown, and the failure is disclosed on the page.
- **Calendar.** Annualization uses the measured sessions per year of the exchange calendar over the window. For each instrument the run records bars, expected calendar sessions and coverage.
- **Benchmark.** By default this is the market's index (NIFTY 50 or S&P 500). It is shown as **buy-and-hold with no costs** on the same sessions.

## Metrics

Total return, CAGR, annualized volatility, Sharpe, Sortino, max drawdown and its duration, Calmar, trade count, fees, slippage cost, annualized turnover, exposure time, average gross exposure, round trips, win rate, profit factor, and average win and loss. The same metrics are computed for the benchmark.

Formulas are in [financial-methodology.md](financial-methodology.md). The risk-free rate is configurable per run, with a default of 0%.

## Reproducibility

Each run stores the following:

- Strategy id, **version id** and parameters; all cost, sizing and stop settings; dates; capital; currency; benchmark.
- **Engine version.**
- For every instrument:
  - provider and provider symbol;
  - first and last session, bar count and calendar coverage;
  - a **SHA-256 fingerprint** of the exact bars used: session ordinals plus adjusted OHLCV rounded to 6 dp.

The engine is deterministic: no randomness and no wall-clock dependence. The same inputs and the same fingerprint produce the same result. If the fingerprint changes, the provider data changed, for example through a revision or a re-basing after a corporate action. The run page shows the fingerprint, so you can tell.

## Known biases and limitations

- **Survivorship bias.** The seed universe lists companies that are large *today*. Testing them over the past overstates what an investor could have picked at the time.
- **Adjusted-price execution.** Fills use adjusted opens, which differ from the prices actually traded on that day. Returns are right on a total-return basis, but the share counts and cash levels shown are not the historical traded values.
- **No market impact or liquidity limits** beyond the flat slippage. Volume caps are not applied.
- **Open-auction fills are assumed achievable.** Gaps can make the real open far worse than the signal close. This *is* modelled, because fills happen at the next open rather than at the signal close.
- **Close-based stops** can exit well beyond the stop level after gaps or intraday moves.
- **No taxes**, and no securities transaction tax (STT) or stamp duty modelled separately. Use `fee_bps` and `min_fee` to approximate them.
- **Data quality** depends on yfinance. Flagged bars, such as abnormal jumps, are kept, so a bad print can affect results. Check the provenance tab.
- **Multiple testing.** Trying many parameter sets on the same history and picking the best overfits. Hold out a period you never tune on.
