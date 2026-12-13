# Architecture

QuantEdge is a **modular monolith**: one FastAPI service holding all financial logic, one PostgreSQL database, and a Next.js front end that renders data and never computes financial results itself. There are no message brokers, microservices or broker APIs. The MVP does not need them, and each would add failure modes without adding research value.

```
┌──────────────────────────────── Browser ────────────────────────────────┐
│ Next.js 16 App Router · React 19 · TanStack Query · Tailwind v4 · shadcn │
│ lightweight-charts (price/indicator panes) · Recharts (analytics charts) │
└───────────────┬──────────────────────────────────────────────────────────┘
                │ same-origin  /api/v1/*   (httpOnly cookie `qe_session`)
┌───────────────▼──────────────────────────────────────────────────────────┐
│ Next.js server: rewrite /api/v1/* → API_INTERNAL_URL; proxy.ts gates     │
│ workstation routes (redirect to /login?next=… when no session cookie)    │
└───────────────┬──────────────────────────────────────────────────────────┘
                │
┌───────────────▼──────────────────────────────────────────────────────────┐
│ FastAPI  (app/main.py)                                                   │
│  middleware: request-id · access log · CORS (allow-list)                 │
│  api/v1: auth · markets · research · forecasting · analytics · paper     │
│  ─────────────────────────────── domain ────────────────────────────────│
│  market_data  providers → validation → upsert → provenance/health        │
│  indicators   pure pandas functions (trailing windows only)              │
│  quant        performance metrics (Sharpe, Sortino, drawdown, …)         │
│  features     point-in-time feature set f1 + forward targets             │
│  strategies   catalogue → long/flat signal series                        │
│  backtesting  deterministic daily engine + orchestration                 │
│  forecasting  models, purged walk-forward, registry, predictions         │
│  portfolio    SLSQP optimizer, frontier, bootstrap                       │
│  risk         VaR/CVaR, contributions, thresholds                        │
│  paper_trading Decimal ledger, fill engine, reconciliation               │
│  jobs         in-process thread pool (2 workers), status in job_runs     │
└───────────────┬──────────────────────────────────────────────────────────┘
                │ SQLAlchemy 2 · psycopg 3 · Alembic
┌───────────────▼──────────────────────────────────────────────────────────┐
│ PostgreSQL 17                                                            │
└──────────────────────────────────────────────────────────────────────────┘
          model artifacts (joblib / torch state) → ARTIFACT_DIR (server-side only)
```

## Repository layout

```
backend/
  app/
    api/v1/        HTTP layer: request/response schemas, auth deps, rate limits
    core/          settings, security (argon2, JWT), errors, middleware
    db/            engine/session, declarative base
    models/        SQLAlchemy ORM models
    schemas/       shared Pydantic schemas
    market_data/   providers/, calendars, validation, snapshots, seed, service
    indicators/ quant/ features/ strategies/ backtesting/
    forecasting/ portfolio/ risk/ paper_trading/ jobs/ services/ (audit)
  migrations/      Alembic
  tests/           pytest (unit + API)
frontend/
  app/(auth)/        login, register
  app/(workstation)/ 13 pages (overview … settings), each page.tsx + client view.tsx
  components/shell/  app shell, navigation, global search, auth form
  components/qe/     domain components (charts, data table, instrument picker, …)
  components/ui/     shadcn primitives
  lib/               api client, formatting, types, hooks
  tests/ e2e/        vitest unit tests, Playwright journeys
infrastructure/postgres/init/  creates the quantedge_test database
docs/                this documentation
```

## Request lifecycle

1. The browser calls `/api/v1/...` on the web origin. Next.js rewrites the request to the API, so the session cookie stays same-origin and CORS is not involved in normal use.
2. `RequestIdMiddleware` assigns or propagates `X-Request-ID` and logs method, path, status and latency.
3. The route's Pydantic model validates the body and query. Constraints such as ranges, list lengths and enums are declared on the schema.
4. `get_current_user` reads the JWT. It takes it from the `qe_session` cookie, or from an `Authorization: Bearer` header for API clients. User-scoped queries always filter on `user_id`. A resource owned by another user returns **404**, so its existence is not leaked.
5. Expensive routes also depend on a per-client sliding-window rate limiter.
6. Domain code runs. Long work (backtests, model training, market refresh) is queued as a **job**: the route returns `202` with a job id, and the UI polls `/jobs/{id}`.
7. Errors are raised as typed `AppError`s. They are rendered as one envelope: `{"error": {"code", "message", "details", "request_id"}}`.

## Persistence

| Table | Purpose |
|---|---|
| `users` | Account, argon2 hash, default market, preferences (risk thresholds) |
| `instruments` | Universe: symbol, exchange, country, **currency**, provider + provider symbol, benchmark flag |
| `market_bars` | Daily/intraday OHLCV, adjusted close, adjustment factor, validation flags, provider, fetched_at |
| `data_fetch_log` | Provenance: every fetch, with request range, rows, rejections and status |
| `provider_health` | Rolling success/failure, latency and last error per provider |
| `watchlists`, `watchlist_items` | User watchlists |
| `strategies`, `strategy_versions` | Strategy definitions. Every edit creates an immutable version |
| `backtest_runs`, `backtest_trades` | Run config, metrics, equity curve, data fingerprint; fills |
| `model_registry`, `model_predictions` | Trained models: evaluation JSON, artifact reference, promotion; predictions and realized outcomes |
| `portfolios`, `portfolio_positions` | Saved portfolios (quantities and cost) |
| `paper_accounts`, `paper_orders`, `paper_trades`, `paper_positions`, `paper_ledger_entries` | Simulated trading. The ledger is append-only and the source of truth |
| `job_runs` | Background job status, progress, message, result reference |
| `audit_logs` | User-visible audit trail (logins, orders, resets, runs) |

Conventions:

- **Time.** All timestamps are stored as UTC (`timestamptz`). Session dates are exchange-local dates. The UI converts to exchange wall-clock time where relevant, for example intraday charts.
- **Currency.** Every instrument, backtest and paper account has an explicit ISO currency. Mixing currencies is rejected:
  - Backtests require all instruments to share the run currency.
  - Paper orders must match the account currency.
  - Optimizer and risk requests must be single-currency.
- **Money.** Paper-trading values use `Decimal`, rounded half-even to 6 dp. Analytics use float64, which is appropriate for statistics.
- **Migrations.** These are Alembic-only. The API container runs `alembic upgrade head` before starting.

## Background jobs

`app/jobs/runner.py` is a `ThreadPoolExecutor(max_workers=2)`. Each job writes its status, progress (0–1) and message to `job_runs`.

On startup, any job left `queued` or `running` is marked `failed` with an explicit *interrupted* reason, so it never silently disappears.

This design is deliberate for a single-instance MVP. Horizontal scaling would require replacing it with a durable queue such as RQ, Celery or Arq. The `job_runs` contract was designed so the UI would not change.

## Security

| Control | Implementation |
|---|---|
| Passwords | argon2id (`argon2-cffi`), minimum length enforced |
| Sessions | HS256 JWT in an `httpOnly`, `SameSite=Lax` cookie, `Secure` when `COOKIE_SECURE=true` |
| Production guard | With `ENVIRONMENT=production`, the API refuses to start if `JWT_SECRET` is short or a default, or if `COOKIE_SECURE` is false |
| Authorization | Every user-scoped query filters by owner. Foreign resources return 404 |
| Input validation | Pydantic schemas with explicit bounds. Provider responses are treated as untrusted and pass through validation before storage |
| CORS | Explicit allow-list (`CORS_ORIGINS`), credentials on, limited methods and headers |
| Rate limiting | Per-user or per-IP sliding window on expensive endpoints (`EXPENSIVE_RATE_LIMIT_PER_MINUTE`, default 20/min) |
| Secrets | Environment variables only. `.env.example` is committed and `.env` is git-ignored |
| Artifacts | Model files live under `ARTIFACT_DIR`. API responses never include file paths |
| Open redirects | The login `next` parameter accepts only same-site relative paths (`lib/safe-next.ts`) |
| Audit | Security- and money-relevant actions are written to `audit_logs` |

## Front end

- **Rendering.** Server components render the page shells and metadata. Client `view.tsx` components fetch data with TanStack Query. `cacheComponents` is enabled, and dynamic hooks sit inside `<Suspense>` boundaries.
- **Market context.** A global *Market* selector (India or US) scopes the universe, benchmarks, currency formatting (₹ with Indian digit grouping, or $), and defaults on every page. Market-scoped forms remount on change, so state from one market never leaks into the other.
- **No dead controls.** Every button either performs an action or links to a working route.
- **Long-running actions.** These show job progress, and paper-trading actions require confirmation.
- **Charts.**
  - Price and indicator panes use `lightweight-charts` v5. Indicator panes sit in the same chart, so they share the time axis and crosshair.
  - Statistical charts use Recharts, with frontier, heatmap and histogram views.
- **Accessibility.** Form labels are bound to their controls, icon buttons have labels, and focus is visible. The e2e suite drives the UI through accessible names.
