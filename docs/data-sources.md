# Data sources

QuantEdge shows **only data it fetched from a named provider**. It does not generate, interpolate or back-fill prices. The only synthetic series in the repository are in the automated test suite, and they never reach the database the application uses.

When data is missing or stale, the UI says so and offers a refresh. It never substitutes a placeholder.

## Providers

### yfinance (default, no key)

The [`yfinance`](https://github.com/ranaroussi/yfinance) library is an **unofficial** client for Yahoo Finance.

| Property | Value |
|---|---|
| Coverage | NSE (`.NS`), BSE (`.BO`), US listings, indices (`^NSEI`, `^BSESN`, `^GSPC`, …) |
| Daily bars | Full history, requested with `auto_adjust=False` |
| Intraday bars | `1m`–`60m` for recent days only. Shown on the Research *Intraday* tab and **not stored** |
| Quote (paper trading) | Close of the latest 1-minute bar. **Delayed**, not real-time |
| Adjustment | OHLC are split-adjusted. `Adj Close` is split- **and** dividend-adjusted. Both are stored |

Limitations, which are also surfaced in the UI on the provider status popover and the Provenance tab:

- The terms of use favour personal and research use. Do not redistribute the data.
- Rate limits are undocumented. The adapter retries with exponential backoff (`PROVIDER_MAX_RETRIES=3`, base 1.5 s).
- Yahoo can change its responses without notice. A failed fetch is recorded, shown, and never silently ignored.
- **BSE coverage is incomplete.** Some `.BO` symbols return little or no history. Prefer the NSE listing for research.
- Quotes are delayed by an exchange-dependent amount, so intraday views are informational.

### Alpha Vantage (optional, key-gated)

The adapter is disabled unless `ALPHA_VANTAGE_API_KEY` is set. It uses the free `TIME_SERIES_DAILY` endpoint, which returns **unadjusted** prices only. Its bars are stored with `adj_close = NULL` and status `unadjusted_only`.

An instrument is bound to exactly one provider. Adjusted and unadjusted series are therefore never mixed.

## Universe

On first start the API seeds **instrument metadata only**:

| Group | Count | Examples |
|---|---|---|
| NSE equities | 35 | RELIANCE, TCS, HDFCBANK, INFY, ICICIBANK, ITC |
| BSE equities | 8 | BSE listings of large caps (patchy history; see above) |
| US equities and ETFs | 34 | AAPL, MSFT, NVDA, SPY, … |
| Indices | 6 | NIFTY 50, NIFTY Bank, SENSEX; S&P 500, NASDAQ Composite, Dow Jones. All are flagged as benchmarks; NIFTY 50 and S&P 500 are the defaults |

Users can add more instruments from the Markets page. The page searches the provider, and the new instrument is validated by fetching its history.

Survivorship bias: the seed is a list of **today's** large companies. Backtests over it inherit survivorship bias, which is documented in [backtesting-assumptions.md](backtesting-assumptions.md).

## Ingestion pipeline

```
resolve instrument → provider adapter → fetch (retries) → normalize → validate → upsert → provenance + provider health
```

1. **Completed sessions only.** The fetch range is clipped to the exchange's *last completed session*, taken from its calendar. An in-progress daily bar is never stored, so partial-day data cannot leak into indicators, features or signals.
2. **Incremental.** `ensure_history` fetches only the missing range. The default lookback is 12 years.
3. **Re-basing.** When Yahoo re-bases adjusted history after a dividend or split, the stored adjustment factors on the overlap no longer match. The ingest detects this, writes nothing, and re-fetches the full history. Without this step the series would show a fake return at the seam.
4. **Upsert** on `(instrument_id, session_date)`.
5. **Provenance.** Every fetch writes a `data_fetch_log` row with the requested range, rows received, upserted and rejected, quality issues (the first 200), status and any error. `provider_health` tracks success rate, latency and the last error.

## Validation

`app/market_data/validation.py`. Each row is checked as follows:

| Check | Severity | Action |
|---|---|---|
| Missing or non-finite price | error | Row rejected |
| Price ≤ 0 | error | Row rejected |
| High < max(open, close, low) | error | Row rejected |
| Low > min(open, close, high) | error | Row rejected |
| Negative volume | error | Row rejected |
| Duplicate session date | error | Later duplicate dropped |
| \|close / previous close − 1\| > 25% | warning | Kept, flagged `abnormal_jump` for review |
| Adjustment factor change > 2% | info | Kept, flagged `adjustment_event` (split or dividend) |
| Zero volume | flag | Kept; `zero_volume` flag stored on the bar |
| Bar on a day the exchange calendar marks closed | info | Kept, flagged |
| Calendar sessions with no provider bar | info | Reported as `missing_sessions` (count and examples) |

A fetch with any rejected rows is logged as `partial`. One that returns nothing is logged as `error`.

## Adjustment basis

For each bar, `adj_factor = adj_close / close`. Analytics, features, strategies and backtests use **total-return adjusted OHLC**:

```
adj_open = open × adj_factor    adj_high = high × adj_factor
adj_low  = low  × adj_factor    adj_close = provider Adj Close
```

Signals and fills therefore share one price basis, and dividends are not double-counted. Charts default to adjusted prices with an *Adjusted* switch; raw prices are available on the Research page.

Paper trading uses **unadjusted** quotes and bars, because that is what a real order would trade at. See [paper-trading-rules.md](paper-trading-rules.md).

## Freshness

Every instrument response carries a `freshness` block:

| Field | Meaning |
|---|---|
| `provider`, `provider_symbol`, `adjustment_policy` | Where the data came from and how it is adjusted |
| `first_session`, `last_session`, `bar_count` | Stored coverage |
| `last_completed_exchange_session` | Latest session that should exist, from the exchange calendar |
| `is_stale` | `true` when the stored data ends before that session |
| `last_fetch_at`, `last_fetch_status`, `last_fetch_error`, `last_successful_fetch_at` | Fetch history |
| `timezone` | Exchange timezone (Asia/Kolkata or America/New_York) |

The UI shows a freshness badge wherever prices appear. The Markets page refreshes a whole market as a background job.

## Exchange calendars

The [`exchange_calendars`](https://github.com/gerrymanoim/exchange_calendars) package supplies the calendars:

| Exchange | Calendar | Timezone |
|---|---|---|
| NSE, BSE | `XBOM` | Asia/Kolkata |
| NYSE, NASDAQ | `XNYS` | America/New_York |

Calendars drive several things:

- Market open/closed status.
- The last completed session.
- Next-session fills in paper trading.
- Missing-session checks.
- **Annualization**: periods per year are the *measured* sessions per year on the calendar, not a blanket 252.

## Currency

Indian instruments are priced in **INR** and US instruments in **USD**. No FX conversion is performed anywhere.

- Backtests, portfolios, risk analyses and paper accounts are single-currency.
- Requests that mix currencies are rejected with a validation error.
- INR values are formatted with Indian digit grouping (₹10,00,000).
