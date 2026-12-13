# Changelog

All notable changes to QuantEdge. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow [SemVer](https://semver.org/).

## [0.1.0] — 2026-12-13

The first complete MVP: a research, backtesting, forecasting, portfolio/risk and **simulated** paper-trading workstation for NSE/BSE and US equities.

### Added

#### Backend (FastAPI, Python 3.13)

- **Core.**
  - Environment-only settings with a production startup guard (strong `JWT_SECRET`, `COOKIE_SECURE`).
  - Typed error envelope, request-id middleware and access logging.
  - Per-client rate limiting on expensive endpoints.
  - Restricted CORS.
- **Auth.** Register, login, logout and profile. argon2id hashes; JWT in an httpOnly `SameSite=Lax` cookie or a Bearer header. Audit log.
- **Market data.**
  - yfinance adapter (daily, intraday, delayed quote) and a key-gated Alpha Vantage adapter.
  - OHLCV validation (rejects and flags); completed sessions only.
  - Adjustment-factor storage with re-basing detection and full re-fetch.
  - Provenance log, provider health and freshness.
  - Exchange calendars (XBOM, XNYS) with measured sessions per year.
  - Seed universe: 35 NSE and 8 BSE equities, 34 US equities and ETFs, 6 indices.
- **Indicators.** SMA, EMA, RSI (Wilder), MACD, Bollinger, ATR, stochastic, OBV, VWAP, rolling volatility.
- **Performance metrics.** CAGR, volatility, Sharpe, Sortino, drawdown and duration, Calmar, beta and alpha, trade statistics.
- **Strategies.** SMA and EMA crossover, RSI and Bollinger mean reversion, MACD momentum, time-series momentum. Versioned definitions.
- **Backtesting engine.** Next-open fills, fees and slippage, whole shares, sizing, close-based stops, benchmark, SHA-256 data fingerprints, CSV export.
- **Forecasting.**
  - Feature set `f1`: 24 point-in-time features.
  - Return, direction and volatility targets.
  - Baseline, Random Forest, XGBoost, LSTM and TCN models.
  - Purged expanding walk-forward validation, naive baselines and documented promotion checks.
  - Empirical prediction intervals and outcome tracking.
- **Portfolio optimizer.** Equal weight, minimum variance, maximum Sharpe and mean–variance (SLSQP, bounds), Ledoit–Wolf covariance, efficient frontier, bootstrap weight ranges. Saved portfolios.
- **Risk.** Historical, normal and Student-t VaR/CVaR with multi-day horizons, Euler contributions, concentration, correlation, sector exposure, user thresholds and alerts.
- **Paper trading.** INR and USD accounts; market and limit GTC orders; delayed-quote and next-bar fills; buying-power reservations; idempotency keys; Decimal append-only ledger; reconciliation; reset epochs.
- **Jobs.** In-process job runner with progress reporting and interrupted-job recovery.
- **Database.** Alembic migration for the full schema. 83 pytest tests.

#### Frontend (Next.js 16, React 19, Tailwind v4, shadcn/ui)

- **App shell.**
  - Grouped navigation and a global Ctrl+K search over instruments and pages.
  - Market selector (India/US) with ₹ Indian digit grouping or $.
  - Provider-status and job-notification popovers, user menu, mobile navigation.
- **Pages.** All 13 workstation pages: Overview, Markets, Watchlists, Research, Strategy Lab, Backtests (list and detail), Model Lab, Forecasting, Portfolio, Risk, Paper Trading, Reports, Settings. Also sign-in and register.
- **Charts.**
  - lightweight-charts v5 for price and indicator panes, plus intraday views in exchange wall-clock time.
  - Recharts for the efficient frontier, histograms, heatmaps, calibration and curves.
- **Disclaimers.** Freshness badges on prices, *Simulation* banners on paper trading, research disclaimers, and a confirmation step before paper orders and resets.
- **Tests.** Vitest unit tests and Playwright end-to-end journeys.

#### Operations and docs

- Dockerfiles for the API (uv, CPU PyTorch, non-root, migrations on start) and the web app (standalone, non-root).
- Docker Compose stack, `.env.example` and a Render Blueprint (`render.yaml`).
- Documentation: README, PROJECT_STATUS, and `docs/` (architecture, data sources, financial methodology, model evaluation, backtesting assumptions, paper-trading rules, API reference, deployment).

### Fixed (during MVP hardening)

- A comma-separated `CORS_ORIGINS` crashed settings parsing. It now accepts comma lists or JSON.
- Hosted `postgres://` / `postgresql://` URLs now use the psycopg 3 driver automatically.
- `API_INTERNAL_URL` accepts a bare `host:port`.
- Form labels were not bound to their controls. This was an accessibility bug, found by the e2e suite.
- Charts lost their fitted range after a container resize.
- Duplicate symbols across NSE and BSE were indistinguishable in movers.
- The API image no longer bundles the uv download cache (about 1.6 GB smaller).
