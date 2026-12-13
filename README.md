# QuantEdge

> **Disclaimer.** QuantEdge is an educational quantitative research and simulated trading platform. Its forecasts and analytics are uncertain, are not guaranteed investment returns, and are not personalized investment recommendations.

QuantEdge is a full-stack quantitative research workstation for **Indian (NSE/BSE) and US equities**. It covers market data with provenance, technical analytics, a strategy lab, deterministic backtesting, walk-forward ML forecasting with baselines, portfolio optimization, VaR/CVaR risk analysis and **simulated** paper trading on a double-entry-style cash ledger.

The platform has no broker connection and places no real orders. Every paper-trading screen is labelled *Simulation*.

---

## Contents

- [What is implemented](#what-is-implemented)
- [Architecture at a glance](#architecture-at-a-glance)
- [Quick start (Docker)](#quick-start-docker)
- [Local development](#local-development)
- [Testing](#testing)
- [Configuration](#configuration)
- [Data sources and their limits](#data-sources-and-their-limits)
- [Documentation](#documentation)
- [Project status](#project-status)

---

## What is implemented

| Area | Status | Notes |
|---|---|---|
| Auth (register / login / logout, httpOnly JWT cookie, argon2) | ✅ Implemented | Ownership checks on every user-scoped resource |
| Market data (yfinance daily + intraday, validation, provenance, freshness) | ✅ Implemented | Only completed sessions are stored; Alpha Vantage adapter is key-gated and off by default |
| Exchange calendars (NSE/BSE via XBOM, US via XNYS) | ✅ Implemented | Sessions, holidays, open/closed status |
| Markets overview, indices, movers, universe, add-instrument | ✅ Implemented | Movers are computed from stored bars, never from live quotes |
| Watchlists | ✅ Implemented | |
| Research workstation (chart, 10 indicators, analytics, intraday, provenance) | ✅ Implemented | |
| Strategy Lab (6 long-only rule strategies, versioned, clone) | ✅ Implemented | ML-assisted strategies are **planned** |
| Backtesting (next-open fills, costs, stops, benchmark, SHA-256 data fingerprint, CSV) | ✅ Implemented | Reproducible: same inputs → same result |
| Model Lab (baseline, Random Forest, XGBoost, LSTM, TCN; purged walk-forward) | ✅ Implemented | Promotion requires beating naive baselines |
| Forecasting (point forecast + empirical interval, outcome tracking) | ✅ Implemented | Non-promoted models are clearly flagged |
| Portfolio optimizer (equal weight, min-variance, max-Sharpe, mean-variance, frontier, bootstrap) | ✅ Implemented | Ledoit–Wolf covariance option |
| Risk (historical / normal / Student-t VaR & CVaR, Euler contributions, correlation, thresholds) | ✅ Implemented | |
| Paper trading (market/limit, GTC, fees, slippage, ledger, reconcile, reset epochs) | ✅ Implemented | Long-only, whole shares, no margin |
| Reports (CSV exports) | ✅ Implemented | PDF export is not implemented; backtest pages are print-friendly |
| Background jobs (backtests, training, refresh) | ⚠️ Partial | In-process thread pool; single instance only |
| Rate limiting | ⚠️ Partial | In-process per-client limiter on expensive endpoints; single instance only |
| ARIMA/GARCH volatility models | ⏳ Planned | EWMA (RiskMetrics) is used as the volatility baseline instead |
| Corporate actions in paper trading | ⏳ Planned | Backtests use total-return adjusted prices; paper positions are not adjusted for splits/dividends |
| Real broker integration | ❌ Out of scope | By design |

The honest, detailed status lives in [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Architecture at a glance

```
Browser ──► Next.js 16 (App Router, React 19, Tailwind v4, shadcn/ui)
              │  /api/v1/*  (server-side rewrite; same-origin cookie)
              ▼
            FastAPI modular monolith (Python 3.13)
              ├─ market_data   providers (yfinance, Alpha Vantage) → validate → store → provenance
              ├─ indicators / quant / features
              ├─ strategies / backtesting
              ├─ forecasting   (scikit-learn, XGBoost, PyTorch)
              ├─ portfolio / risk
              ├─ paper_trading (Decimal ledger)
              └─ jobs          (in-process thread pool, status in job_runs)
              ▼
            PostgreSQL 17  (UTC timestamps, Alembic migrations)
```

See [docs/architecture.md](docs/architecture.md).

## Quick start (Docker)

Prerequisites: Docker Desktop (Compose v2).

```bash
cp .env.example .env          # edit JWT_SECRET at minimum
docker compose up --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 (`WEB_PORT`) |
| API | http://localhost:8010/api/v1 (`API_PORT`) |
| API docs (OpenAPI / Swagger) | http://localhost:8010/api/v1/docs |
| PostgreSQL | localhost:5433 (`POSTGRES_PORT`) |

The API container runs `alembic upgrade head` on start. It also seeds the instrument universe: 35 NSE and 8 BSE equities, 34 US equities and ETFs, and 6 indices. The seed is **metadata only**; price history is fetched from yfinance on first use or when you press *Refresh* on the Markets page.

## Local development

Prerequisites:

- Python 3.13 with [uv](https://docs.astral.sh/uv/)
- Node.js 22+
- Docker, used only for PostgreSQL

```bash
# 1. Database
docker compose up -d db

# 2. API  (http://localhost:8010)
cd backend
uv sync                      # installs CPU-only PyTorch from the PyTorch index
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8010

# 3. Web  (http://localhost:3000)
cd frontend
npm install
npm run dev                  # proxies /api/v1/* to API_INTERNAL_URL (default http://localhost:8010)
```

The backend reads `.env` from the repository root or from `backend/`. With no `DATABASE_URL` set, it falls back to the Docker database on port 5433.

## Testing

```bash
# Backend: unit + API tests (SQLite by default; set TEST_DATABASE_URL to use PostgreSQL)
cd backend
uv run pytest
uv run ruff check .

# Frontend: static checks and unit tests
cd frontend
npm run lint
npm run typecheck
npm test

# Frontend: end-to-end (API and web must be running; downloads real yfinance data)
npx playwright install chromium
npm run e2e
```

The end-to-end suite registers a fresh user and runs the core journey:

1. Search, then research, then check provenance.
2. Create a strategy, run a backtest, and verify the reproducibility fingerprint.
3. Open a paper account, place an order and reconcile the ledger.
4. Sign out.

A second spec exercises the optimizer, the risk engine and Model Lab training.

## Configuration

All configuration comes from environment variables. See [.env.example](.env.example) for the full list. The important ones:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL (`postgresql+psycopg://…`) |
| `JWT_SECRET` | Session-token signing key. In `ENVIRONMENT=production` the API refuses to start with a weak or default value |
| `COOKIE_SECURE` | `true` behind HTTPS (required in production) |
| `CORS_ORIGINS` | Comma-separated origins allowed to call the API directly |
| `API_INTERNAL_URL` | Where the Next.js server forwards `/api/v1/*` |
| `ALPHA_VANTAGE_API_KEY` | Optional. Enables the Alpha Vantage adapter |
| `EXPENSIVE_RATE_LIMIT_PER_MINUTE` | Per-client limit for backtests, training, optimization, refreshes |

Secrets live only in environment variables. `.env` is git-ignored. Model artifact paths and database credentials are never sent to the browser.

## Data sources and their limits

QuantEdge needs **no API key**. The default provider is **yfinance**, an unofficial Yahoo Finance client. That means:

- Data is delayed, not real-time, and may be revised.
- The service has undocumented rate limits and can break without notice.
- Its terms of use favour personal and research use.
- BSE coverage is incomplete.

Every price shown in the app carries its provider, fetch time and freshness. Demo or missing data is labelled, never fabricated. Details: [docs/data-sources.md](docs/data-sources.md).

## Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Components, data flow, persistence, jobs, security |
| [docs/data-sources.md](docs/data-sources.md) | Providers, validation rules, adjustment, freshness, calendars |
| [docs/financial-methodology.md](docs/financial-methodology.md) | Returns, annualization, Sharpe/Sortino, drawdown, optimizer, VaR/CVaR |
| [docs/model-evaluation.md](docs/model-evaluation.md) | Features, targets, walk-forward protocol, baselines, promotion rules |
| [docs/backtesting-assumptions.md](docs/backtesting-assumptions.md) | Execution conventions, costs, sizing, stops, reproducibility, biases |
| [docs/paper-trading-rules.md](docs/paper-trading-rules.md) | Order types, fill rules, fees, ledger, reconciliation, resets |
| [docs/api-reference.md](docs/api-reference.md) | Every endpoint, errors, auth, rate limits |
| [docs/deployment.md](docs/deployment.md) | Docker, Render, Vercel, production checklist |

## Project status

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what is complete, partial or known to be limited, and [CHANGELOG.md](CHANGELOG.md) for history.

---

*QuantEdge is an educational quantitative research and simulated trading platform. Its forecasts and analytics are uncertain, are not guaranteed investment returns, and are not personalized investment recommendations.*
