# API reference

Base path: **`/api/v1`**. The interactive OpenAPI (Swagger) docs, generated from the code, are served at **`/api/v1/docs`**, and the schema at `/api/v1/openapi.json`. This page summarises the API's conventions and endpoints; the OpenAPI schema is authoritative for field-level detail.

## Conventions

| Topic | Convention |
|---|---|
| Format | JSON. Dates are `YYYY-MM-DD` (exchange session dates); timestamps are ISO-8601 UTC |
| Money | Paper-trading amounts are **decimal strings**, so precision is never lost to floats. Analytics values are numbers |
| Currency | Every money-bearing resource states its `currency` / `base_currency` (`INR` or `USD`) |
| Auth | `qe_session` httpOnly cookie (set by login/register), or `Authorization: Bearer <token>` |
| Ownership | User-scoped resources belonging to another user return **404** |
| Pagination | `limit` (1–500, default 50) and `offset` on list endpoints |
| Request id | Send `X-Request-ID` or one is generated. It is echoed in the response header and in error bodies |
| Jobs | Long operations return **202** `{"job_id", "entity_id", …}`. Poll `GET /jobs/{job_id}` until `status` is `succeeded` or `failed` |
| Market | `market` query parameter: `IN` or `US` |

### Errors

Every error uses one envelope:

```json
{"error": {"code": "validation_failed", "message": "Invalid request", "details": [...], "request_id": "1fa6cd04d71a46ca"}}
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `bad_request` | Generic invalid operation |
| 401 | `unauthorized` | Missing or invalid session |
| 403 | `forbidden` | Not allowed |
| 404 | `not_found` | Missing, or owned by someone else |
| 409 | `conflict` | State conflict (for example, cancelling a filled order, or an email already registered) |
| 422 | `validation_failed` | Schema or domain validation. `details` lists `{loc, msg, type}` for schema errors |
| 429 | `rate_limited` | Expensive-endpoint limit exceeded. `details.retry_after_seconds` |
| 502 | `provider_error` | The market-data provider failed or returned unusable data |
| 500 | `internal_error` | Unexpected. Details are logged server-side and not returned |

### Rate-limited endpoints

These endpoints are limited to `EXPENSIVE_RATE_LIMIT_PER_MINUTE` requests per minute per user (or per IP when unauthenticated). The default is 20.

- `POST /markets/refresh`
- `GET /instruments/provider-search`
- `POST /instruments`
- `POST /instruments/{id}/refresh`
- `GET /instruments/{id}/intraday`
- `POST /backtests/run`
- `POST /models/train`
- `POST /models/{id}/predict`
- `POST /portfolios/optimize`
- `GET /portfolios/{id}/risk`
- `POST /risk/analyze`

## Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | — | `{"status", "database", "time"}` |
| GET | `/health/data-providers` | — | Provider status, success rates, latency, last error, configured or not |

## Auth

| Method | Path | Body / query | Description |
|---|---|---|---|
| POST | `/auth/register` | `email`, `password` (8–128), `display_name`, `default_market` (`IN`/`US`) | Creates the account and sets the session cookie |
| POST | `/auth/login` | `email`, `password` | Sets the session cookie; returns the user and token |
| POST | `/auth/logout` | — | Clears the cookie |
| GET | `/auth/me` | — | Current user, including preferences and risk thresholds |
| PATCH | `/auth/me` | `display_name`, `default_market`, `risk_thresholds{var_95_1d, max_drawdown, annualized_volatility, max_position_weight}` | Update the profile |

## Markets and instruments

| Method | Path | Body / query | Description |
|---|---|---|---|
| GET | `/markets/overview` | `market` | Sessions (open/closed, next open/close), indices, movers, freshness |
| GET | `/markets/universe` | `market`, `exchange`, `asset_type`, `q` | Universe with latest stored snapshot per instrument |
| GET | `/markets/indices` | `market` | Index snapshots |
| POST | `/markets/refresh` | `market`*, `indices_only` | **Job.** Fetches missing bars for the market |
| GET | `/instruments/search` | `q`, `market`, `exchange`, `asset_type`, `limit` | Search the stored universe |
| GET | `/instruments/batch` | `ids`* (comma-separated) | Several instruments at once |
| GET | `/instruments/provider-search` | `q`* | Search the provider for new symbols |
| POST | `/instruments` | `provider_symbol`, `company_name`, `exchange` (`NSE`/`BSE`/`NYSE`/`NASDAQ`), `asset_type` | Add and validate an instrument (fetches its history) |
| GET | `/instruments/{id}` | — | Instrument, latest snapshot and `freshness` |
| GET | `/instruments/{id}/history` | `start`, `end`, `adjusted` | Daily bars, validation flags and provenance |
| GET | `/instruments/{id}/indicators` | `names`, `start`, `end`, `adjusted` | Indicator series (for example `sma_20`, `rsi_14`, `macd_12_26_9`, `bb_20_2.0`, `atr_14`, `stoch_14_3`, `obv`, `vol_20`) |
| GET | `/instruments/{id}/analytics` | `benchmark_id`, `years`, `vol_window` | Return and risk statistics, cumulative vs benchmark, drawdown, rolling volatility, beta/alpha |
| GET | `/instruments/{id}/intraday` | `interval` (`1m`…`60m`), `period` | Recent intraday bars with session VWAP. Delayed and not stored |
| POST | `/instruments/{id}/refresh` | — | Fetch missing bars now |

## Watchlists

| Method | Path | Body | Description |
|---|---|---|---|
| GET | `/watchlists` | — | Watchlists with items and snapshots |
| POST | `/watchlists` | `name` | Create |
| DELETE | `/watchlists/{id}` | — | Delete |
| POST | `/watchlists/{id}/items` | `instrument_id` | Add an instrument |
| DELETE | `/watchlists/{id}/items/{instrument_id}` | — | Remove an instrument |

## Strategies and backtests

| Method | Path | Body / query | Description |
|---|---|---|---|
| GET | `/strategies/catalog` | — | Strategy types with parameter specs (defaults, ranges) |
| GET | `/strategies` | `limit`, `offset` | The user's strategies |
| POST | `/strategies` | `name`, `strategy_type`, `description`, `config{params, sizing_method, position_fraction, max_exposure, stop_loss_pct, take_profit_pct}` | Create (version 1) |
| GET | `/strategies/{id}` | — | Strategy with its version history |
| PUT | `/strategies/{id}` | Same fields | Creates a **new version** |
| DELETE | `/strategies/{id}` | — | Delete. Past backtests keep their version snapshot |
| POST | `/strategies/{id}/clone` | — | Copy as a new strategy |
| POST | `/backtests/run` | `strategy_id`, `instrument_ids` (1–10), `start_date`, `end_date`, `initial_capital`, `currency`, `benchmark_instrument_id`, `fee_bps`, `min_fee`, `slippage_bps`, `rf_annual`, `name` | **Job.** Runs a backtest |
| GET | `/backtests` | `limit`, `offset` | The user's runs |
| GET | `/backtests/{id}` | — | Config, metrics, benchmark metrics, assumptions, data reference (SHA-256), round trips |
| DELETE | `/backtests/{id}` | — | Delete a run |
| GET | `/backtests/{id}/trades` | `limit`, `offset` | Fills |
| GET | `/backtests/{id}/equity-curve` | — | Equity, cash, exposure, drawdown and benchmark per session |
| GET | `/backtests/{id}/export.csv` | — | Fills as CSV |

## Jobs

| Method | Path | Description |
|---|---|---|
| GET | `/jobs` | The user's recent jobs |
| GET | `/jobs/{id}` | `kind`, `status` (`queued`/`running`/`succeeded`/`failed`), `progress` 0–1, `message`, `error`, `entity_type`, `entity_id` |

## Models and forecasting

| Method | Path | Body / query | Description |
|---|---|---|---|
| GET | `/models/catalog` | — | Model types, targets, horizons, default hyperparameters, feature list |
| POST | `/models/train` | `model_type`, `target`, `horizon` (1/5/20), `instrument_ids` (1–10), `start_date`, `end_date`, `seed`, `n_folds` (3–8), `hyperparams`, `name` | **Job.** Walk-forward evaluation, then final fit |
| GET | `/models` | `limit`, `offset` | Registry |
| GET | `/models/{id}` | — | Model summary, promotion decision and reason |
| DELETE | `/models/{id}` | — | Delete the model, its artifact and its predictions |
| GET | `/models/{id}/metrics` | — | Full evaluation: OOS metrics, baselines, folds, regimes, instruments, calibration, importance, OOS sample |
| POST | `/models/{id}/predict` | `instrument_id` | Prediction from the latest completed session, with an interval where available |
| GET | `/models/{id}/predictions` | `limit`, `offset` | Predictions, with realized outcomes once matured |

## Portfolio and risk

| Method | Path | Body / query | Description |
|---|---|---|---|
| POST | `/portfolios/optimize` | `instrument_ids` (1–25), `objective`, `expected_return_method`, `user_expected_returns`, `covariance_method`, `lookback_days`, `min_weight`, `max_weight`, `bounds`, `risk_free_rate`, `risk_aversion`, `frontier_points`, `bootstrap_draws` | Weights, ex-ante stats, frontier, bootstrap ranges, correlation, assumptions |
| GET | `/portfolios` | — | Saved portfolios |
| POST | `/portfolios` | `name`, `base_currency`, `positions[{instrument_id, quantity, average_price}]` | Save |
| PUT | `/portfolios/{id}` | Same | Replace |
| DELETE | `/portfolios/{id}` | — | Delete |
| GET | `/portfolios/{id}/allocation` | — | Market values and weights at the latest close |
| GET | `/portfolios/{id}/risk` | `confidence`, `horizon`, `lookback_days` | Risk analysis of a saved portfolio |
| POST | `/risk/analyze` | One of `weights{instrument_id: w}`, `portfolio_id` or `paper_account_id`; plus `lookback_days`, `confidence`, `horizon`, `benchmark_id` | Full risk report (VaR/CVaR three ways, contributions, correlation, sectors, thresholds and alerts) |
| POST | `/risk/var` | `instrument_id`, `lookback_days`, `confidence`, `horizon` | Single-instrument VaR |
| POST | `/risk/cvar` | Same | Single-instrument CVaR |
| GET | `/overview` | — | Dashboard summary: paper accounts, recent backtests, models, risk alerts and activity |

## Paper trading (simulation)

| Method | Path | Body / query | Description |
|---|---|---|---|
| GET | `/paper/accounts` | — | Accounts with summary |
| POST | `/paper/accounts` | `name`, `base_currency`, `initial_capital`, `fee_bps`, `min_fee`, `slippage_bps` | Open an account |
| GET | `/paper/accounts/{id}` | — | Summary: cash, buying power, equity, P&L, epoch. Processes pending orders first |
| POST | `/paper/accounts/{id}/process` | — | Evaluate pending orders now |
| POST | `/paper/accounts/{id}/reset` | `confirm_name` | New epoch. History is kept |
| GET | `/paper/accounts/{id}/ledger` | `all_epochs`, `limit`, `offset` | Cash ledger |
| GET | `/paper/accounts/{id}/reconcile` | — | Ledger vs cache, fills vs positions |
| POST | `/paper/orders` | `account_id`, `instrument_id`, `side`, `order_type`, `quantity`, `limit_price`, `idempotency_key` | Submit. A rejection is returned as an order with `status: REJECTED` and `reject_reason` |
| GET | `/paper/orders` | `account_id`*, `status`, `limit`, `offset` | Orders |
| DELETE | `/paper/orders/{id}` | — | Cancel a pending order |
| GET | `/paper/positions` | `account_id`* | Positions with last close and unrealized P&L |
| GET | `/paper/trades` | `account_id`* , `limit`, `offset` | Fills with price source and realized P&L |
| GET | `/paper/performance` | `account_id`* | Equity curve and metrics for the current epoch |

## Example

```bash
# log in (cookie jar), then run a backtest and poll the job
curl -c jar -H 'content-type: application/json' \
  -d '{"email":"you@example.com","password":"…"}' http://localhost:8010/api/v1/auth/login

curl -b jar -H 'content-type: application/json' -d '{
  "strategy_id": 1, "instrument_ids": [12], "start_date": "2018-01-01", "end_date": "2025-12-31",
  "initial_capital": 1000000, "fee_bps": 5, "slippage_bps": 5
}' http://localhost:8010/api/v1/backtests/run
# → 202 {"job_id": 7, "entity_id": 3, ...}

curl -b jar http://localhost:8010/api/v1/jobs/7
curl -b jar http://localhost:8010/api/v1/backtests/3
```
