# Model evaluation

Daily equity returns are close to unpredictable. A forecasting model is only interesting if it beats simple **naive baselines** out of sample, measured without leakage.

QuantEdge records every model it trains, whether or not it is useful. It **promotes** only models that pass documented checks, and it shows the evidence for both outcomes.

Code: `app/features/builder.py`, `app/forecasting/{pipeline,models,service}.py`.

## Targets

For each instrument and session *t*, with horizon *h* ∈ {1, 5, 20} sessions:

| Target | Definition | Task |
|---|---|---|
| `return` | Forward log return `ln(C_{t+h} / C_t)` on adjusted closes. Shown to users as a simple return | Regression |
| `direction` | `1` if the forward return is > 0, else `0` | Classification (probability of up) |
| `volatility` | Annualized realized volatility of daily log returns over (t, t+h]. Requires h ≥ 5 | Regression |

Targets look **forward**. They are built separately from features and used only as labels.

## Features (version `f1`)

There are 24 point-in-time features. Each one at session *t* uses only bars ≤ *t*; every window is trailing.

| Group | Features |
|---|---|
| Lagged returns | `lag_ret_1` … `lag_ret_5` (daily log returns) |
| Trailing returns | `ret_10`, `ret_20`, `ret_60` |
| Volatility | `vol_5`, `vol_20`, `vol_60` (std of log returns) |
| Trend | `close_sma20`, `close_sma50`, `sma20_sma50` (relative distances) |
| Oscillators | `rsi_14` (scaled to 0–1), `macd_hist_norm` (histogram / price), `bb_pct_b`, `atr_norm` (ATR / price) |
| Volume | `volume_z` (log volume vs its 20-day mean) |
| Momentum | `mom_120` |
| Market context | `bench_ret_1`, `bench_ret_5`, `bench_vol_20`, `rel_strength_20` (vs NIFTY 50 or S&P 500) |

Calendar features (day-of-week and so on) are deliberately excluded: there is no documented justification for them in this feature set.

## Models

| Model | Type | Default hyperparameters |
|---|---|---|
| `baseline_mean` | Training-set mean (regression) or base rate (classification) | — |
| `random_forest` | scikit-learn | 300 trees, depth 6, min leaf 50, max features 0.5 |
| `xgboost` | Gradient boosting | 300 rounds, depth 3, learning rate 0.03, subsample 0.8, colsample 0.8, λ 1.0 |
| `lstm` | PyTorch, sequence | seq_len 30, hidden 32, 1 layer, dropout 0.1, ≤30 epochs, patience 5 |
| `tcn` | PyTorch, dilated causal convolutions | seq_len 30, 32 channels, kernel 3, 4 levels, dropout 0.1 |

- **Data.** Training pools 1–10 instruments from **one market** over a window that defaults to 10 years. Each instrument needs at least 400 sessions.
- **Scaling.** Scalers are fitted on training rows only, inside each model.
- **Seeds.** Every run uses a fixed seed (default 42) for NumPy, scikit-learn, XGBoost and PyTorch.

## Validation protocol: purged, expanding walk-forward

```
dates:  |================ train (expanding) ================|purge|== test k ==|
fold 1: |───────── 50% ─────────|pg|─ T1 ─|
fold 2: |──────────── 50% + T1 ────────|pg|─ T2 ─|
...
```

1. Pooled session dates are split **chronologically** and never shuffled.
2. The first 50% of dates is the initial training window. The remainder is split into `n_folds` test blocks (default 5, range 3–8).
3. **Purge.** Fold *k* trains on dates strictly before its test block, minus the last `h` sessions. A training label's forward window therefore never overlaps the test period.
4. **Early stopping.** Deep models stop early on the chronological **tail (last 15%) of the training window**, never on test data.
5. Out-of-sample (OOS) predictions from all folds are concatenated and evaluated together. The same splits produce the baselines.

After evaluation, the **final model** is refit on all labelled data. Its artifact is used for live predictions, and its scores are the walk-forward OOS numbers, never in-sample ones.

## Metrics

| Task | Metrics |
|---|---|
| Return (regression) | MAE, RMSE, correlation(pred, actual), directional accuracy (sign agreement on non-zero outcomes) |
| Volatility (regression) | MAE, RMSE, correlation |
| Direction (classification) | Accuracy, precision, recall, F1 at 0.5, **ROC-AUC**, **Brier score**, log loss, base rate, calibration table (decile bins: mean predicted vs observed frequency) |

Additional diagnostics:

- Per-fold metrics.
- Metrics **by instrument** and **by benchmark regime** (benchmark above or below its trend). These are reported only where n ≥ 50.
- An OOS scatter of the latest 400 predictions.
- Training curves for deep models.
- Feature importance: the model's own importances where available, otherwise **permutation importance** on the last fold (increase in RMSE or Brier when a feature is shuffled).

## Baselines

| Target | Baselines |
|---|---|
| Return | Zero return (random walk); historical mean of the training window; *always-up* directional accuracy |
| Direction | Base rate (training-set frequency of up moves) |
| Volatility | Trailing realized volatility (persistence); **EWMA (RiskMetrics, λ = 0.94)** |

## Promotion criteria

A model is promoted only if **all** checks pass:

| Target | Checks |
|---|---|
| All | At least 3 walk-forward folds |
| Return | OOS RMSE < zero-return baseline **and** directional accuracy > max(0.5, always-up rate) |
| Direction | OOS ROC-AUC ≥ 0.52 **and** Brier score < base-rate Brier |
| Volatility | OOS RMSE < trailing realized-vol baseline **and** < EWMA baseline |

The result and every check are stored and shown on the Model Lab page, for example "Not promoted — failed: …".

Non-promoted models can still produce predictions for study. The Forecasting page then shows a prominent warning that the model did not beat its baselines.

## Predictions and outcome tracking

- **Inputs.** A prediction uses features built from the latest **completed** session. It records the as-of date, horizon and target.
- **Return and volatility intervals.** These are **empirical**: the 5th and 95th percentiles of OOS residuals are added to the point forecast, giving a nominal 90% interval. Return intervals are computed in log space and converted to simple returns. Volatility intervals are floored at 0. The intervals assume residuals are stable over time, and they are not guaranteed coverage.
- **Direction output.** Direction models output `P(up)`. Read it against the calibration table.
- **Market scope.** Predictions are only allowed for instruments in the model's training market.
- **Outcomes.** Once `h` sessions have passed, a prediction is **resolved** with the realized simple return or realized volatility. The Forecasting page lists predictions next to their outcomes, so the live track record can be checked.

## Interpretation

- A promoted model has beaten naive baselines **historically, on this universe and window**. It is not evidence of future profitability, and the margin is usually small.
- **Pooled models** fit the common behaviour across instruments. A model can be promoted overall and still fail on individual names; see the by-instrument breakdown.
- **Regime dependence** is common. Check the by-regime breakdown before trusting a model.
- **Not modelled:** ARIMA and GARCH are not implemented. EWMA serves as the volatility benchmark.
- **ML-assisted trading strategies** are planned, not implemented. Forecasts are not wired into backtests or paper trading.
