# QUANTEDGE
## Complete Product Blueprint & Claude Opus 5.5 Master Development Brief

**Document type:** Product requirements + technical specification + implementation contract  
**Project:** QuantEdge  
**Category:** AI × Technology × Quantitative Finance  
**Target build:** 4-week MVP  
**Markets:** India (NSE/BSE) + United States (NYSE/NASDAQ)  
**Modes:** Research + Historical Backtesting + Paper Trading  
**AI scope:** Advanced machine learning + deep learning  
**Design direction:** Bloomberg-grade information density × futuristic fintech visual language

> **Instruction to Claude:** Treat this document as the source of truth for product intent, scope, architecture, design, workflows, quality gates and delivery. Inspect the working directory before changing anything. Build the actual application incrementally; do not stop at mockups, static pages or a generated code skeleton.

---

# 0. Product north star

QuantEdge is a quantitative research and simulated trading workstation for users who want to investigate markets, formulate systematic strategies, evaluate them honestly on historical data, analyze portfolio risk and practice execution with virtual capital.

The product must feel like a serious analytical workstation—not a generic stock dashboard, a signal-selling website or an AI chatbot.

**Product promise:** Research deeper. Test every assumption. Understand risk. Simulate with discipline.

**Primary user journey:**

1. Select a market and instrument.
2. Inspect historical prices, market context and technical features.
3. Explore a model forecast with its horizon, uncertainty and evaluation history.
4. Configure a systematic strategy.
5. Backtest it using defensible execution assumptions.
6. Inspect trades, equity curve, benchmark-relative performance and drawdowns.
7. Examine portfolio allocation and risk.
8. Move to paper trading and simulate orders with virtual capital.
9. Review performance and learn from the trade ledger.

**Non-goals for the four-week MVP:**
- Real-money brokerage execution.
- Claims of guaranteed returns or reliable future price prediction.
- High-frequency trading or exchange co-location.
- Institutional real-time market-data licensing.
- A full options-pricing/trading suite.
- Reinforcement learning as a release blocker.
- Microservices for the sake of architectural fashion.

---

# 1. Locked project decisions

| Decision | Specification |
|---|---|
| Product name | QuantEdge |
| Markets | India and US equities |
| Exchanges | NSE, BSE, NYSE, NASDAQ where data provider supports them |
| Modes | Research, backtesting, paper trading |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| UI primitives | shadcn/ui, Lucide |
| Charts | Lightweight Charts for financial charts; Recharts for analytics |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL; Supabase may provide managed Postgres/Auth |
| Data science | pandas, NumPy, SciPy, statsmodels |
| ML | scikit-learn, XGBoost, PyTorch |
| Deep learning | LSTM baseline; TCN as a second sequence model if schedule permits |
| Background jobs | Start with FastAPI background tasks for lightweight jobs; add Redis/Celery only when needed |
| Testing | pytest, frontend unit tests, Playwright |
| Local environment | Docker Compose |
| Deployment | Vercel frontend + Render-compatible API + managed PostgreSQL, or equivalent |
| Timeline | Four weeks |
| UI | Hybrid Bloomberg-inspired workstation + refined futuristic fintech aesthetic |

**Engineering decision:** Build a modular monolith with clearly separated domain modules. Do not introduce distributed services unless a measured requirement justifies them.

---

# 2. Product experience and design system

## 2.1 Visual identity

Create a premium dark-first analytical workstation.

- Base surfaces: midnight navy, graphite and deep slate.
- Primary accent: electric cyan / cool blue.
- Secondary accent: restrained violet.
- Positive values: accessible green.
- Negative values: accessible red.
- Neutral information: cool grey.
- Typography: highly legible sans-serif for UI; tabular numerals for prices and metrics.
- Borders: thin and low-contrast.
- Effects: restrained glow, subtle gradients, purposeful motion only.
- Density: compact, information-rich, with clear hierarchy.
- Charts: readable axes, units, legends, tooltips and time ranges.
- Responsive: desktop-first workstation; usable tablet and mobile layouts.

Avoid:
- Excessive glassmorphism.
- Giant hero sections inside the authenticated application.
- Decorative gradients behind every card.
- Random animated backgrounds that compete with data.
- Fake ticker tapes or fabricated live prices.
- Red/green as the only means of communicating status.

## 2.2 Application shell

Persistent left navigation:
1. Overview
2. Markets
3. Watchlists
4. Instrument Research
5. AI Forecasting
6. Strategy Lab
7. Backtesting
8. Portfolio Optimizer
9. Risk Analytics
10. Paper Trading
11. Model Lab
12. Reports
13. Settings

Global header:
- Global instrument search.
- Market selector (India / US).
- Selected exchange / currency context.
- Data freshness / provider status.
- Notification centre.
- User menu.

## 2.3 Required page experiences

### Overview
- Market indices only when data is available.
- Watchlist snapshot.
- Portfolio / paper-account equity curve.
- Recent backtests.
- Risk alerts.
- Model evaluation summary.
- Recent activity.
- Clear empty states for a new account.

### Markets
- Market selector.
- Index overview.
- Instrument search and filters.
- Top movers only when source data supports the calculation.
- Market-session status based on exchange calendar and timezone.
- Provider and timestamp disclosure.

### Instrument Research
- OHLCV candlestick chart.
- Volume panel.
- Configurable timeframe.
- Technical indicator overlays.
- Return and volatility panels.
- Instrument metadata.
- Benchmark comparison.
- Data provenance and corporate-action adjustment note.

### AI Forecasting
- Model selector.
- Instrument and horizon selector.
- Prediction output expressed as expected return / volatility / directional probability where supported.
- Prediction interval or uncertainty estimate where method supports it.
- Model version and last training date.
- Evaluation metrics and baseline comparison.
- Explicit notice: model outputs are uncertain research estimates, not trade instructions.

### Strategy Lab
- Strategy catalogue.
- Parameter editor.
- Entry / exit logic summary.
- Position sizing and exposure controls.
- Save strategy and version.
- Run backtest action.

### Backtesting
- Strategy, universe, date range and benchmark selectors.
- Initial capital and base currency.
- Fee and slippage configuration.
- Execution convention disclosure.
- Equity curve, drawdown curve and benchmark comparison.
- CAGR, total return, volatility, Sharpe, Sortino, max drawdown, win rate, profit factor, turnover, trade count.
- Trade ledger and reproducibility metadata.

### Portfolio Optimizer
- Asset basket.
- Expected return methodology selector.
- Covariance window.
- Constraints and max position weights.
- Equal-weight baseline.
- Minimum variance.
- Maximum Sharpe / mean-variance where assumptions are supplied.
- Efficient frontier where mathematically appropriate.
- Allocation and correlation views.
- Sensitivity / estimation-risk explanation.

### Risk Analytics
- Historical VaR.
- Parametric VaR with distribution assumptions.
- CVaR / expected shortfall.
- Rolling volatility.
- Drawdown.
- Beta against selected benchmark.
- Concentration and exposure.
- Configurable alert thresholds.

### Paper Trading
- Virtual account and initial capital.
- Search instrument.
- Simulated market and limit orders.
- Positions, cash, orders, trades and equity.
- Fees and slippage.
- Order status and rejection reasons.
- Explicit simulation label on every relevant screen.
- No real broker execution.

### Model Lab
- Train / evaluate supported models.
- Job status and errors.
- Feature set and target horizon.
- Model registry.
- Experiment comparison.
- Feature importance where meaningful.
- Walk-forward results.
- Prediction history and actual outcome tracking.

---

# 3. System architecture

Use a modular monolith. Keep the backend authoritative for financial computations, account balances, simulated execution and persisted results.

```mermaid
flowchart TB
    U[User] --> FE[Next.js / TypeScript UI]
    FE --> API[FastAPI REST API]
    API --> AUTH[Authentication and authorization]
    API --> DATA[Market Data Service]
    API --> QUANT[Quantitative Analytics]
    API --> ML[ML Training and Inference]
    API --> BT[Backtesting Engine]
    API --> PORT[Portfolio and Risk Engine]
    API --> PAPER[Paper Trading Engine]
    DATA --> PROVIDERS[Market Data Providers]
    DATA --> DB[(PostgreSQL)]
    AUTH --> DB
    QUANT --> DB
    ML --> ART[Model Artifact Storage]
    ML --> DB
    BT --> DB
    PORT --> DB
    PAPER --> DB
    API --> CACHE[Optional Redis Cache / Jobs]
```

## 3.1 Backend domain boundaries

- `market_data`: provider adapters, instrument mapping, ingestion, validation, caching.
- `instruments`: canonical instrument master and exchange-aware symbols.
- `indicators`: pure indicator calculations.
- `features`: point-in-time feature engineering.
- `forecasting`: targets, model training, inference, evaluation and registry.
- `strategies`: strategy definitions, parameter validation and signal generation.
- `backtesting`: simulation clock, execution model, accounting, trades and metrics.
- `portfolio`: allocations, covariance and optimization.
- `risk`: VaR, CVaR, drawdown, beta, exposure and alerts.
- `paper_trading`: accounts, orders, simulated fills, positions and ledger.
- `auth`: identity, ownership, permissions and sessions.
- `reports`: persisted summaries and exportable outputs.

## 3.2 Key architectural rules

1. Keep financial math in tested backend modules.
2. Frontend must not calculate authoritative account balances or P&L.
3. Use UTC for stored timestamps; render in exchange-local timezone.
4. Store currency explicitly; never silently mix INR and USD.
5. Use decimal-safe accounting for money and quantities where required; document rounding.
6. Store provider and retrieval timestamps with market data.
7. Distinguish adjusted and unadjusted prices.
8. Use versioned strategy configurations and model artifacts.
9. Make backtests reproducible from stored configuration and data references.
10. Enforce user ownership at API and database boundaries.

---

# 4. Core workflows and flowcharts

## 4.1 End-to-end product workflow

```mermaid
flowchart TD
    A[Sign in] --> B[Choose India or US market]
    B --> C[Search / select instrument]
    C --> D[Inspect data and indicators]
    D --> E{Research path}
    E --> F[Run model forecast]
    E --> G[Create / select strategy]
    F --> H[Review uncertainty and model evaluation]
    G --> I[Configure strategy parameters]
    H --> I
    I --> J[Configure backtest]
    J --> K[Run historical simulation]
    K --> L[Review metrics, trades and drawdown]
    L --> M{Satisfied with research?}
    M -->|No| I
    M -->|Yes| N[Create / select paper account]
    N --> O[Submit simulated order]
    O --> P[Update order, cash and position ledger]
    P --> Q[Monitor portfolio and risk]
```

## 4.2 Market data ingestion workflow

```mermaid
flowchart TD
    A[Scheduled or user-triggered request] --> B[Resolve canonical instrument]
    B --> C[Select provider adapter]
    C --> D[Request historical OHLCV]
    D --> E{Provider response valid?}
    E -->|No| F[Retry / rate-limit handling]
    F --> G{Retries remain?}
    G -->|Yes| D
    G -->|No| H[Record provider failure]
    E -->|Yes| I[Normalize schema and timezone]
    I --> J[Validate OHLCV and duplicates]
    J --> K[Apply documented adjustment policy]
    K --> L[Upsert into market data store]
    L --> M[Record provenance and freshness]
    M --> N[Expose data through API]
```

## 4.3 ML experiment workflow

```mermaid
flowchart TD
    A[Select instrument universe and horizon] --> B[Load point-in-time market data]
    B --> C[Validate data and corporate actions]
    C --> D[Build features using past data only]
    D --> E[Create chronological train / validation / test splits]
    E --> F[Fit naive baseline]
    F --> G[Train selected model]
    G --> H[Walk-forward evaluation]
    H --> I[Calculate forecast and trading-relevant metrics]
    I --> J[Compare with baseline]
    J --> K{Meets documented criteria?}
    K -->|No| L[Record experiment; do not promote]
    K -->|Yes| M[Register model version]
    M --> N[Generate timestamped forecasts]
    N --> O[Later join predictions to realized outcomes]
```

## 4.4 Backtesting workflow

```mermaid
flowchart TD
    A[User configures backtest] --> B[Validate dates, assets, currency and capital]
    B --> C[Load historical data and benchmark]
    C --> D[Check data quality and coverage]
    D --> E[Generate signals using available information]
    E --> F[Advance simulation clock]
    F --> G[Apply next eligible execution rule]
    G --> H[Apply fees, spread and slippage]
    H --> I[Update cash, positions and equity]
    I --> J[Record orders and trades]
    J --> K{More bars?}
    K -->|Yes| F
    K -->|No| L[Calculate performance and risk metrics]
    L --> M[Persist configuration, data reference and results]
    M --> N[Display reproducible report]
```

## 4.5 Paper trading workflow

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Rejected: Validation fails
    Pending --> Cancelled: User cancels before fill
    Pending --> Filled: Eligible simulated execution
    Filled --> [*]
    Rejected --> [*]
    Cancelled --> [*]
```

Paper order lifecycle must be transactional. Validate account ownership, market session, instrument, quantity, available cash / holdings and supported order type before changing balances. Persist order, fill, ledger and position changes atomically.

## 4.6 Portfolio optimization workflow

```mermaid
flowchart TD
    A[Select asset basket] --> B[Load aligned return history]
    B --> C[Validate history and currency]
    C --> D[Estimate expected returns and covariance]
    D --> E[Select objective and constraints]
    E --> F[Run optimizer]
    F --> G[Validate weights and feasibility]
    G --> H[Compare with equal-weight baseline]
    H --> I[Calculate expected risk and return]
    I --> J[Display allocation and assumptions]
```

---

# 5. Functional requirements by module

## Module A — Market Intelligence

**MVP requirements**
- Search instruments by symbol and company name.
- India / US market context.
- Canonical instrument ID and provider symbol mapping.
- Historical OHLCV at supported intervals.
- Candlestick and volume charts.
- Watchlists.
- Data source, last updated time and stale-data indicator.
- Exchange calendar / market-session awareness.

**Instrument fields**
- `id`, `symbol`, `company_name`, `exchange`, `country`, `currency`, `asset_type`, `provider_symbol`, `is_active`.

**Data providers to evaluate**
- yfinance for prototyping and supported historical research use, subject to provider terms and availability.
- Alpha Vantage.
- Twelve Data.
- Financial Modeling Prep.
- Polygon / other licensed providers if access is available.
- Official exchange / licensed feeds only where access and terms permit.

Do not promise free, complete, real-time NSE/BSE/US feeds. Provider terms, rate limits, symbol coverage, delays and adjusted data differ. Implement provider adapters and surface limitations.

**Market conventions**
- India: Asia/Kolkata, INR, exchange-specific calendar.
- US: America/New_York, USD, exchange-specific calendar.
- Store timestamps in UTC.
- Do not align markets by naïvely assuming identical trading days.
- Any cross-market portfolio must explicitly state its base currency and FX conversion source.

## Module B — Technical Analysis

Implement tested, reusable functions:
- SMA and EMA.
- RSI.
- MACD.
- Bollinger Bands.
- ATR.
- Stochastic oscillator.
- OBV.
- VWAP only where intraday volume data supports it.
- Rolling returns and volatility.

Each function needs defined lookback, warm-up behavior, null handling and unit tests. No future observations may enter a feature.

## Module C — AI Forecasting

Forecast research targets, not certainty:
- Forward 1-, 5- and 20-session returns where data supports it.
- Realized future volatility over defined horizons.
- Directional classification as an optional target.

Priority models:
1. Naive / historical mean baseline.
2. Random Forest.
3. XGBoost.
4. LSTM in PyTorch.
5. TCN as stretch / second deep-learning architecture.
6. ARIMA / GARCH as statistical baselines or volatility models where appropriate.

Features:
- Lagged returns.
- Rolling returns and volatility.
- Moving averages.
- RSI / MACD / Bollinger features.
- Volume changes.
- Momentum.
- Benchmark returns.
- Calendar features only when justified.

Evaluation:
- Chronological train / validation / test splits.
- Walk-forward evaluation.
- MAE / RMSE for regression.
- Directional accuracy.
- Precision / recall / F1 and ROC-AUC for suitable classification targets.
- Calibration and uncertainty where supported.
- Baseline comparison.
- Performance by instrument, period and market regime where sample size permits.

Never randomly shuffle time series. Fit scalers and transformations only on training data. Avoid leakage from overlapping target horizons. Record feature version, data period, seed, hyperparameters, artifact version and metrics.

Prediction output must include instrument, prediction timestamp, horizon, predicted return, predicted volatility, directional probability where applicable, model version and uncertainty information.

## Module D — Strategy Lab

Implement versioned strategy interface and baseline strategies:
- SMA crossover.
- EMA crossover.
- RSI mean reversion.
- MACD momentum.
- Bollinger mean reversion.
- Simple momentum.
- ML-assisted signal as an optional research strategy.

Each strategy defines entry, exit, sizing, stop-loss / take-profit if used, max exposure, benchmark and rebalance frequency. Parameter validation is mandatory. A signal is not an order; execution belongs to the backtesting or paper-trading engine.

## Module E — Backtesting Engine

Implement a deterministic, reproducible simulator.

Required inputs:
- Strategy version and parameters.
- Instrument(s) / universe.
- Date range.
- Initial capital and currency.
- Benchmark.
- Fee model.
- Slippage model.
- Position-sizing method.
- Execution convention.

**Critical anti-bias rules**
- Signals formed at close cannot fill at that same close unless the explicit execution model justifies it.
- Use next eligible bar / open or a clearly documented alternative.
- No future data in signal generation.
- Account for delisted / survivorship issues when relevant and disclose dataset limitations.
- Include transaction costs, spread / slippage assumptions and market sessions.
- Avoid double-counting dividends or corporate actions.
- Do not mix adjusted close for signal generation with incompatible unadjusted execution prices.
- Record every fill and cash / position change.

Metrics:
- Total return.
- CAGR.
- Annualized volatility.
- Sharpe.
- Sortino.
- Maximum drawdown.
- Calmar.
- Win rate.
- Profit factor.
- Average win / loss.
- Trade count.
- Exposure.
- Turnover.
- Benchmark excess return.

Use the correct trading-calendar annualization factor and disclose it. Do not use a universal 252-day assumption blindly for every market / frequency.

## Module F — Portfolio Optimizer

MVP:
- Equal-weight portfolio.
- Minimum variance.
- Mean-variance / maximum Sharpe only with documented expected-return assumptions.
- Long-only constraints.
- Maximum position weight.
- User-supplied allocation constraints.
- Correlation matrix.
- Efficient frontier where feasible.

Use aligned return observations and a consistent currency basis. Explain estimation risk and sensitivity to expected returns. Validate weights, feasibility and sum-to-one constraints.

## Module G — Risk Intelligence

Implement:
- Historical VaR.
- Parametric VaR with explicit distribution assumptions.
- CVaR / expected shortfall.
- Rolling volatility.
- Maximum drawdown.
- Beta to a selected benchmark.
- Correlation and concentration.
- Gross / net exposure.
- Configurable risk alerts.

Define confidence level, holding period, return frequency, portfolio valuation basis and sign convention. Explain that VaR is not a maximum possible loss.

## Module H — Paper Trading

Virtual capital only. No real-money brokerage connection.

MVP:
- Create paper account.
- Set initial capital and base currency.
- Simulated market and limit orders.
- Buy / sell.
- Positions and cash ledger.
- Realized / unrealized P&L.
- Fees and slippage.
- Order / trade history.
- Account equity curve.
- Reset only with explicit confirmation.

Market orders must use a documented simulated fill rule. Limit orders must respect limit-price conditions. Do not fill orders outside supported market sessions unless the simulator explicitly models it. Prevent negative cash / short positions unless margin / shorting is deliberately implemented and tested. Backend is authoritative.

## Module I — Model Lab

- Select model, instrument / universe, target and horizon.
- Configure features.
- Submit training / evaluation job.
- Show real job status and failure details.
- Compare model versions.
- Inspect metrics, baseline and feature importance where meaningful.
- View prediction history and realized outcomes.
- Promote only models that meet documented criteria.

---

# 6. Financial mathematics and conventions

Implement formulas in a dedicated, tested quantitative library. Define return type, sampling frequency, annualization and currency before calculation.

## Returns
Simple return:
`r_t = P_t / P_(t-1) - 1`

Log return:
`g_t = ln(P_t / P_(t-1))`

Portfolio return for weights `w` and asset returns `r`:
`r_p = w' r` for the stated rebalancing convention.

## CAGR
`CAGR = (Ending Value / Beginning Value)^(1 / Years) - 1`

Years must reflect elapsed time or a documented annualization convention.

## Sharpe
`Sharpe = (mean(r_p - r_f)) / std(r_p - r_f) × annualization_factor`

Use matching periodic risk-free rate and portfolio return frequency. Document whether sample or population standard deviation is used.

## Sortino
`Sortino = mean(excess return) / downside deviation × annualization_factor`

Document target return and downside deviation convention.

## Maximum drawdown
`Drawdown_t = Equity_t / RunningPeak_t - 1`

`Maximum Drawdown = min(Drawdown_t)`

## Historical VaR
For loss variable `L`, VaR at confidence `c` is the `c` quantile of the loss distribution under the selected horizon and sample.

## CVaR
Expected loss conditional on loss exceeding the VaR threshold, with a clearly documented quantile convention.

## Portfolio variance
`σ_p² = w' Σ w`

## Mean-variance objective
A documented objective such as maximizing:
`w' μ - (λ / 2) w' Σ w`
subject to declared constraints.

Do not silently mix daily, weekly and annual quantities. Add hand-calculated reference cases for every important metric.

---

# 7. Data architecture and data quality

## 7.1 Data categories

1. Market bars: OHLCV, interval, timestamp, provider, currency, adjustment status.
2. Instrument metadata: symbol, exchange, country, currency, provider mapping.
3. Benchmark series.
4. Optional fundamentals and macro data as stretch scope.
5. Model feature and prediction datasets.
6. Backtest and paper-trade ledgers.

## 7.2 Validation checks

- Duplicate instrument/time/interval rows.
- Missing bars and market holidays.
- `high >= max(open, close, low)`.
- `low <= min(open, close, high)`.
- Non-positive prices.
- Negative volume.
- Abnormal jumps and split events.
- Timezone conversion errors.
- Currency mismatches.
- Stale provider response.
- Adjusted/unadjusted consistency.

Preserve provenance: provider name, fetch timestamp, provider timestamp, adjustment policy and data quality status.

## 7.3 Data fallback policy

- If a provider fails, show a clear error and last-known timestamp.
- Cached data may be displayed only with a stale label.
- Never fabricate candles, index values, movers or forecasts.
- Seed data must be visibly labelled as demo/sample data.
- Do not silently fall back to another provider with incompatible adjustment conventions.

---

# 8. Database model

Use PostgreSQL with SQLAlchemy models and Alembic migrations. Add appropriate foreign keys, uniqueness constraints, indexes and ownership rules.

Minimum tables:

| Table | Important fields |
|---|---|
| users / profiles | id, email, display_name, created_at |
| instruments | id, symbol, company_name, exchange, country, currency, asset_type, provider_symbol |
| market_bars | id, instrument_id, timestamp, interval, OHLCV, adjusted_close, provider, adjustment_status |
| watchlists | id, user_id, name, created_at |
| watchlist_items | id, watchlist_id, instrument_id |
| strategies | id, user_id, name, type, config, version, created_at |
| backtest_runs | id, user_id, strategy_id, dates, capital, currency, assumptions, metrics, status |
| backtest_trades | id, backtest_run_id, instrument_id, timestamps, prices, quantity, fees, slippage, pnl |
| model_registry | id, name, type, version, target, horizon, feature_version, config, metrics, artifact_path |
| model_predictions | id, model_id, instrument_id, timestamp, horizon, predicted_return, predicted_volatility, probability, actual_return |
| portfolios | id, user_id, name, base_currency, created_at |
| portfolio_positions | id, portfolio_id, instrument_id, quantity, average_price |
| paper_accounts | id, user_id, name, base_currency, initial_capital, cash_balance |
| paper_orders | id, paper_account_id, instrument_id, type, side, quantity, limit_price, status, created_at |
| paper_trades | id, paper_order_id, instrument_id, side, quantity, execution_price, fees, slippage, executed_at |
| audit_logs | id, user_id, action, entity_type, entity_id, metadata, created_at |

Additional tables are allowed when needed: data-provider health, job runs, account ledger entries, market calendars, FX rates and strategy versions.

**Important:** For robust paper accounting, use an immutable ledger of cash movements and fills. Do not rely only on a mutable `cash_balance` field. Balance should reconcile to the ledger.

Use row-level security if using Supabase directly from clients. If all access goes through FastAPI, enforce authorization in the backend too. Never expose service-role keys to the browser.

---

# 9. API contract

Prefix all routes with `/api/v1`. Use Pydantic schemas, consistent errors, pagination, authentication and authorization.

| Domain | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Markets | `GET /markets/overview`, `GET /markets/indices` |
| Instruments | `GET /instruments/search`, `GET /instruments/{id}`, `GET /instruments/{id}/history`, `GET /instruments/{id}/indicators` |
| Watchlists | `GET /watchlists`, `POST /watchlists`, `POST /watchlists/{id}/items`, `DELETE /watchlists/{id}/items/{instrument_id}` |
| Models | `POST /models/train`, `GET /models`, `GET /models/{id}`, `GET /models/{id}/metrics`, `POST /models/{id}/predict` |
| Strategies | `GET /strategies`, `POST /strategies`, `GET /strategies/{id}`, `PUT /strategies/{id}`, `POST /strategies/{id}/clone` |
| Backtests | `POST /backtests/run`, `GET /backtests`, `GET /backtests/{id}`, `GET /backtests/{id}/trades`, `GET /backtests/{id}/equity-curve` |
| Portfolios | `GET /portfolios`, `POST /portfolios`, `POST /portfolios/optimize`, `GET /portfolios/{id}/risk`, `GET /portfolios/{id}/allocation` |
| Risk | `POST /risk/var`, `POST /risk/cvar`, `POST /risk/analyze` |
| Paper | `GET /paper/accounts`, `POST /paper/accounts`, `GET /paper/accounts/{id}`, `POST /paper/orders`, `DELETE /paper/orders/{id}`, `GET /paper/orders`, `GET /paper/positions`, `GET /paper/trades`, `GET /paper/performance` |
| Jobs / health | `GET /jobs/{id}`, `GET /health`, `GET /health/data-providers` |

For long-running training and backtests, return a job ID and expose status/result endpoints. Do not block a request indefinitely.

---

# 10. Suggested repository structure

```text
quantedge/
├── frontend/
│   ├── app/
│   ├── components/
│   ├── features/
│   │   ├── overview/
│   │   ├── markets/
│   │   ├── research/
│   │   ├── forecasting/
│   │   ├── strategies/
│   │   ├── backtesting/
│   │   ├── portfolio/
│   │   ├── risk/
│   │   ├── paper-trading/
│   │   └── model-lab/
│   ├── hooks/
│   ├── lib/
│   ├── services/
│   └── types/
├── backend/
│   ├── app/
│   │   ├── api/v1/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── market_data/
│   │   ├── indicators/
│   │   ├── features/
│   │   ├── forecasting/
│   │   ├── strategies/
│   │   ├── backtesting/
│   │   ├── portfolio/
│   │   ├── risk/
│   │   ├── paper_trading/
│   │   └── jobs/
│   ├── migrations/
│   └── tests/
├── docs/
├── scripts/
├── infrastructure/
├── visual-references/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── PROJECT_STATUS.md
├── CHANGELOG.md
└── README.md
```

Adjust the layout if the actual codebase has a better established convention, but preserve domain boundaries.

---

# 11. Four-week delivery plan

## Week 1 — Foundation and market data
- Inspect environment and initialize repository.
- Set up Next.js and FastAPI.
- Configure PostgreSQL and migrations.
- Authentication and user ownership.
- Instrument master and provider adapter.
- Historical OHLCV ingestion and validation.
- Market search, charts and watchlists.
- Overview shell and navigation.

**Exit gate:** A user can sign in, choose India or US, search a supported instrument, view genuine historical bars with provenance and save a watchlist.

## Week 2 — Quant research and ML
- Indicator library and unit tests.
- Feature engineering.
- Baseline, Random Forest and XGBoost.
- LSTM implementation and evaluation.
- TCN only if core models and evaluation are stable.
- Chronological / walk-forward validation.
- Model registry and inference API.
- Forecasting and Model Lab UI.

**Exit gate:** At least two classical ML models and one deep-learning model can be evaluated on a reproducible time-based split and compared with a baseline.

## Week 3 — Strategy, backtesting, risk and paper
- Strategy interface and baseline strategies.
- Deterministic backtesting engine.
- Fee / slippage and next-eligible-bar execution.
- Metrics and trade ledger.
- Portfolio optimizer and risk analytics.
- Paper accounts, orders, fills, positions and ledger.
- End-to-end research → backtest → paper flow.

**Exit gate:** A user can configure a strategy, run a defensible backtest, inspect results and place a simulated order in a virtual account.

## Week 4 — Integration and release
- Complete page integration and error states.
- Financial validation and regression tests.
- Authentication and security review.
- Responsive and browser testing.
- Docker Compose and environment configuration.
- Deployment and health checks.
- README, architecture, methodology and data-source docs.
- Demo script and screenshots.

**Exit gate:** A clean setup works from documentation, the core user journey passes tests and the deployed application clearly labels data freshness and simulation status.

**Scope control:** Four weeks is an MVP target. Deliver reliable end-to-end workflows before adding optional providers, extra deep-learning models or advanced optimization methods.

---

# 12. Testing and acceptance contract

## Unit tests
- Indicator formulas and warm-up behavior.
- Returns and annualization.
- CAGR, Sharpe, Sortino and drawdown.
- VaR / CVaR conventions.
- Portfolio covariance and weights.
- Position sizing.
- Fees and slippage.
- Order validation and accounting.

## Integration tests
- Provider adapter → normalization → database.
- API → database ownership enforcement.
- Backtest run → persisted metrics and trades.
- Model training → artifact → inference.
- Paper order → fill → ledger → position and cash.
- Frontend API error / empty / loading states.

## Financial invariants
- Cash and positions reconcile to the ledger.
- No unexplained cash creation.
- No duplicate fills.
- No invalid negative quantities unless explicitly supported.
- No same-bar look-ahead execution.
- No training/test leakage.
- No incorrect annualization.
- No silent currency conversion.
- No adjusted/unadjusted price inconsistency.
- Backtest reruns with same inputs are reproducible within defined numerical tolerance.

## Release acceptance checklist

- [ ] Authentication and user ownership work.
- [ ] India and US instrument contexts work for configured providers.
- [ ] Historical data loads and displays source / freshness.
- [ ] Technical indicators are tested.
- [ ] Two classical ML models and one deep-learning model are evaluated.
- [ ] Baseline comparison and chronological validation exist.
- [ ] Strategy configuration and versioning work.
- [ ] Backtesting includes fees and slippage.
- [ ] Backtest execution convention is documented.
- [ ] Metrics and trades are persisted and reproducible.
- [ ] Portfolio optimization validates constraints.
- [ ] Risk metrics state their assumptions.
- [ ] Paper trading is virtual-only and ledger-based.
- [ ] Critical end-to-end tests pass.
- [ ] Docker setup works.
- [ ] README and technical documentation are complete.
- [ ] No secrets or fabricated financial data are committed.

---

# 13. Security, reliability and operations

- Keep secrets in environment variables / secret manager.
- Commit `.env.example`, never real `.env`.
- Validate all inputs with Pydantic.
- Enforce ownership on every user-owned resource.
- Use ORM / parameterized queries.
- Restrict CORS to configured origins.
- Add rate limiting to expensive or abuse-prone endpoints.
- Log request IDs and operational errors without leaking secrets.
- Add health checks for API, database and data providers.
- Use retries with backoff for provider failures.
- Surface rate limits and provider outages.
- Add database migrations and backup guidance.
- Do not expose model artifacts or private storage paths publicly.
- Treat imported data and provider responses as untrusted input.

---

# 14. Documentation and portfolio deliverables

Create and maintain:

- `README.md` — setup, screenshots, features, architecture and demo.
- `PROJECT_STATUS.md` — actual status, blockers, bugs, next actions.
- `CHANGELOG.md` — dated changes.
- `docs/architecture.md`.
- `docs/data-sources.md`.
- `docs/financial-methodology.md`.
- `docs/model-evaluation.md`.
- `docs/backtesting-assumptions.md`.
- `docs/paper-trading-rules.md`.
- `docs/api-reference.md`.
- `docs/deployment.md`.

README must clearly separate implemented, partially implemented and planned capabilities. Include a product disclaimer:

> QuantEdge is an educational quantitative research and simulated trading platform. Its forecasts and analytics are uncertain, are not guaranteed investment returns, and are not personalized investment recommendations.

---

# 15. Claude execution protocol

## First action — inspect, do not overwrite

1. Inspect the current working directory and installed tools.
2. If the directory is empty, initialize the project.
3. If files already exist, inspect them and preserve useful work.
4. Identify runtime versions and available services.
5. Check whether provider keys are configured without printing secret values.
6. Create a concise risk register for market data, timezones, financial accounting, model leakage and deployment.

## Before implementation, produce
1. Architecture proposal.
2. Repository structure.
3. Database ERD.
4. API contract outline.
5. Provider evaluation and selected initial provider.
6. Week-by-week implementation checklist.
7. Risk register.
8. First vertical slice plan.

Then begin implementation immediately. Do not wait for another approval for routine engineering choices.

## Vertical-slice priority

Build one real end-to-end path first:

**Instrument search → historical data → chart → indicator → strategy → backtest → metrics and trade ledger.**

Then add forecasting, portfolio/risk and paper trading in the planned order.

## Working discipline

After each major change:
- Run relevant tests.
- Run type checks and lint.
- Run migrations.
- Start the application.
- Verify the actual browser experience.
- Update `PROJECT_STATUS.md`.
- Record unfinished work honestly.

Do not:
- Mark mock data as live.
- Mark unimplemented features complete.
- fabricate model accuracy or performance.
- create dead buttons.
- leave critical pages as static mockups.
- silently swallow errors.
- rewrite working modules without a reason.

When blocked, explain the exact blocker, implement an honest fallback and continue with independent work.

---

# 16. First response expected from Claude

After reading this document, respond with:

1. Your understanding of QuantEdge in no more than 10 bullets.
2. Environment inspection findings.
3. Architecture and repository plan.
4. Provider limitations and proposed first provider.
5. Database ERD / migration plan.
6. Four-week milestone checklist.
7. Highest-risk engineering assumptions.
8. The first vertical slice you will implement.

Then start Week 1. The objective is a working product, not an extended planning discussion.

**FINAL DIRECTIVE:** Build QuantEdge as a serious, testable quantitative finance engineering application. Prioritize correctness, reproducibility, data provenance, risk transparency and a polished professional workstation experience. Every visible feature must be connected to real application logic or explicitly labelled as a demo / planned capability.
