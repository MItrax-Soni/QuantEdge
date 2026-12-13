# Project status

_Last updated: 2026-12-13 · branch `mvp`_

This file is the honest state of the QuantEdge MVP: what works, what is partial, what is missing, and what is known to be weak. The brief (`QUANTEDGE_MASTER_BRIEF.md`) is the reference.

## Summary

All 13 workstation pages and their backend modules are implemented and verified against real yfinance data:

> Overview, Markets, Watchlists, Research, Strategy Lab, Backtests, Model Lab, Forecasting, Portfolio, Risk, Paper Trading, Reports, Settings

The system runs locally (uv + npm, or Docker Compose) and has deployment configuration for Render and Vercel. Nothing has been deployed to a public host yet. That needs the owner's accounts.

## Verification (2026-12-13)

| Check | Result |
|---|---|
| Backend tests (`uv run pytest`) | **83 passed**: indicators, metrics, VaR/CVaR, validation, calendars, features and leakage, walk-forward splits, backtest engine, optimizer, paper-trading ledger and fills, API auth, ownership and validation, settings |
| Backend lint (`ruff check`) | Clean |
| Frontend type-check (`tsc --noEmit`) | Clean |
| Frontend lint (`eslint`, including React Compiler rules) | Clean |
| Frontend unit tests (`vitest`) | **11 passed** (formatting, INR grouping, API client errors, safe redirects) |
| Production build (`next build`) | OK, 21 routes |
| End-to-end (`playwright`) | **3 passed**: core journey (register → search → research/provenance → strategy → backtest → SHA-256 → paper order → reconcile → sign out); optimizer, risk and Model Lab; auth redirect |
| Page smoke (Playwright, all 15 routes) | No console errors, no HTTP ≥ 400 |
| Full market refresh (yfinance) | 82 of 83 instruments refreshed; `ICICIBANK.BO` returned no rows (BSE gap, see below) |
| Docker stack (`docker compose up`) | Migrations applied, health OK, auth redirect, login and data through the web proxy, backtest job succeeded inside the container |
| Docker images (`docker compose build`) | Both build (API ≈ 1.9 GB of Python deps incl. CPU PyTorch; web ≈ 300 MB) |

Backend tests run on SQLite by default. The suite also supports PostgreSQL via `TEST_DATABASE_URL`, but in this cycle it was only run on SQLite. The application itself runs on PostgreSQL 17.

## Feature status

### Complete

- **Auth.**
  - Registration, login and logout with argon2 hashes and an httpOnly JWT cookie.
  - Production startup guard, ownership checks (foreign resources return 404) and a safe `next` redirect.
- **Market data.**
  - yfinance adapter with retries, validation (rejects and flags), provenance log, provider health, and freshness on every price.
  - Completed sessions only; adjustment re-basing detection; exchange calendars for NSE/BSE and NYSE/NASDAQ.
- **Markets and Overview.** Session status, indices, movers from stored bars, universe browser, add instrument via provider search, refresh jobs.
- **Watchlists.** Create, delete, add and remove instruments, with snapshots.
- **Research.**
  - Candlestick chart on adjusted or raw prices with SMA, EMA and Bollinger overlays, and RSI, MACD, volatility, ATR, stochastic and OBV panes.
  - Analytics vs benchmark, intraday with VWAP, and a provenance tab.
- **Strategy Lab.** 6 long-only rule strategies with parameter validation, versioning, clone and delete.
- **Backtesting.**
  - Deterministic engine with next-open fills, fees, slippage, sizing and stops.
  - Benchmark comparison, full metrics, fills and round trips, assumptions, SHA-256 data fingerprints, CSV export and a print view.
- **Model Lab.**
  - Baseline, Random Forest, XGBoost, LSTM and TCN, using purged expanding walk-forward and naive baselines.
  - Documented promotion checks, fold, regime and instrument breakdowns, calibration, and permutation importance.
- **Forecasting.**
  - Point forecast with an empirical interval or P(up), and a non-promoted warning.
  - Outcome resolution and track record.
- **Portfolio.**
  - Four objectives, sample or Ledoit–Wolf covariance, bounds, efficient frontier, bootstrap weight ranges and correlation heatmap.
  - Save as a portfolio.
- **Risk.**
  - Historical, normal and Student-t VaR/CVaR with multi-day horizons, Euler risk contributions, concentration, beta, sectors and correlation.
  - Editable thresholds with alerts, for paper accounts, saved portfolios or custom weights.
- **Paper trading.**
  - Multiple INR and USD accounts, market and limit GTC orders, delayed-quote and next-bar fills, fees and slippage.
  - Buying-power reservations, idempotency keys, Decimal ledger, reconciliation, reset epochs and audit trail.
- **Reports.** Server CSV for backtest trades; client CSVs (verbatim API rows) for equity, ledger, fills, predictions and fold metrics.
- **Settings.** Profile, default market, risk thresholds, provider and system health.
- **Docs.** README, this file, CHANGELOG and 8 documents in `docs/`.

### Partial

| Item | Gap |
|---|---|
| Background jobs | In-process thread pool (2 workers). Jobs interrupted by a restart are marked failed, not resumed. Single instance only |
| Rate limiting | In-process sliding window. Per instance, reset on restart |
| Reports | CSV only. No PDF generation; backtest pages are print-friendly instead |
| Paper-order processing | Pending orders fill when the account is viewed or processed. There is no scheduler, but fills use the correct historical bar |
| Alpha Vantage adapter | Implemented and key-gated. **Not exercised against the live service** (no key available) |

### Not implemented (planned)

- ML-assisted strategies, where forecasts would drive backtests or paper orders.
- ARIMA/GARCH volatility models. EWMA (RiskMetrics) is the volatility baseline.
- Corporate-action processing for paper positions (splits, bonuses, dividends).
- Stop and bracket orders, partial fills, intraday limit evaluation.
- Email verification, password reset and multi-factor authentication.
- Twelve Data and Polygon adapters (no keys available).
- Real-time streaming quotes.

### Out of scope by design

- Real broker connectivity or real-money orders.
- Personalized investment advice.

## Known limitations and risks

1. **yfinance is unofficial.**
   - Data is delayed and can be revised; rate limits are undocumented; the library can break when Yahoo changes.
   - Provenance and provider health make failures visible, but they cannot prevent them.
2. **BSE coverage is patchy.** Several `.BO` symbols return little or no history. NSE listings are the reliable path for Indian equities.
3. **Survivorship bias.** The seed universe is today's large caps, which flatters long backtests.
4. **Close-based stops and adjusted-price fills in backtests.** These are documented simplifications; see [docs/backtesting-assumptions.md](docs/backtesting-assumptions.md).
5. **Forecasting is weak by nature.** Daily return models rarely beat the zero-return baseline by much. Expect most return and direction models to be *not promoted*, which is the honest outcome.
6. **Data is fetched on demand.** A fresh install has instrument metadata but no prices until a page needs them or *Markets → Refresh* runs. The first full refresh takes several minutes.
7. **First-load latency.** Research pages for instruments with no stored history wait for the provider fetch, usually a few seconds.
8. **Heavy API image.** PyTorch and XGBoost make the API image large and need about 1–1.5 GB RAM while training.

## Environment notes

- Development ports: API **8010**, web **3000**, PostgreSQL **5433**. Port 8000 was avoided because another local application uses it, and the Compose default for `API_PORT` is 8010.
- No market-data API keys are configured or required.

## Next steps (suggested)

1. Deploy using `render.yaml`, or Vercel plus a container host. This needs the owner's accounts.
2. Add a durable job queue, such as Redis with RQ or Arq, before running more than one API instance.
3. Implement ML-assisted strategies on top of the existing model registry and backtest engine. They should reuse the walk-forward discipline: no in-sample signals.
4. Add GARCH(1,1) as a volatility model and baseline.
5. Add corporate-action handling to paper trading.
