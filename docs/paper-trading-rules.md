# Paper-trading rules

> **Simulation.** Paper trading uses virtual money only. QuantEdge has no broker connection and never places a real order. Simulated fills are optimistic compared with real markets.

Code: `app/paper_trading/service.py`, `app/api/v1/paper.py`.

## Accounts

- **Opening.** A user can open any number of accounts. Each account has a name, a base currency (**INR or USD**), virtual starting capital, and its own cost settings:

  | Setting | Default | Range |
  |---|---|---|
  | Commission (`fee_bps`) | 5 bps | 0–200 |
  | Minimum fee | 0 | 0–1000 |
  | Slippage (`slippage_bps`) | 5 bps | 0–200 |

- **Currency.** An account trades only instruments in its own currency, so an INR account trades NSE/BSE and a USD account trades US listings. FX is not simulated.
- **Opening deposit.** The account opens with a `DEPOSIT` ledger entry for the starting capital.

## Orders

| Field | Rule |
|---|---|
| Side | `BUY` or `SELL` |
| Type | `MARKET` or `LIMIT` (a limit order requires a positive limit price; a market order must not carry one) |
| Quantity | Positive **whole** number of shares |
| Duration | Good-till-cancelled |
| Instrument | Active, non-index, same currency as the account |
| Idempotency key | Optional (≤ 64 chars). Resubmitting the same key on the same account returns the original order instead of creating a duplicate. The UI generates one per ticket |

The UI asks for confirmation before every submission.

Rejections are **recorded**, not just returned. A rejected order is stored with status `REJECTED` and a reason, and it is written to the audit log.

Pre-trade checks:

- **SELL:** quantity ≤ shares held − shares already committed to pending sells. **Short selling is not supported.**
- **BUY:** the order reserves cash for its estimated cost, which must not exceed buying power. The estimate is:

  ```
  estimated cost = reference price × quantity + estimated fee
  reference price = limit price                          (LIMIT)
                  = last stored close × 1.05             (MARKET, 5% buffer for gaps)
  buying power    = cash − cash reserved by other pending buys
  ```

  A market BUY with no available reference price is rejected.

## Fill rules

### During the exchange session

The engine requests the latest provider quote, which is the close of the most recent 1-minute bar and is **delayed**. If the quote is no more than **30 minutes** old:

| Order | Fill |
|---|---|
| MARKET BUY | quote × (1 + slippage) |
| MARKET SELL | quote × (1 − slippage) |
| LIMIT BUY | Only if quote ≤ limit; price = min(limit, quote × (1 + slippage)) |
| LIMIT SELL | Only if quote ≥ limit; price = max(limit, quote × (1 − slippage)) |

### Otherwise

The order stays `PENDING` in these cases:

- The market is closed.
- The quote is stale or unavailable.
- A limit order is not marketable at the current quote.

Pending orders are evaluated against the **first completed daily bar whose session opened after the order was created**:

| Order | Fill |
|---|---|
| MARKET BUY / SELL | Session open × (1 ± slippage) |
| LIMIT BUY | If open ≤ limit: min(limit, open × (1 + slippage)). Otherwise, if low ≤ limit: at the limit |
| LIMIT SELL | If open ≥ limit: max(limit, open × (1 − slippage)). Otherwise, if high ≥ limit: at the limit |

- **Prices.** Bar-based fills use **unadjusted** prices, the prices actually traded that day. The fill timestamp is that session's open, in UTC.
- **When evaluation runs.** Pending orders are processed whenever the account is opened, when *Process orders* is pressed, and before a cancel. There is no background scheduler, so an order can only fill when one of these happens. Its fill is still based on the correct historical bar.
- **Re-check at fill time.** Cash and holdings are checked again when an order fills. A BUY whose actual cost exceeds the cash available at fill time is `REJECTED` with the amounts. So is a SELL whose holdings are no longer there.

### Fees

Every fill pays `max(min_fee, notional × fee_bps / 10 000)`.

## Accounting

All money is `Decimal`, rounded half-even to 6 dp.

The **cash ledger** (`paper_ledger_entries`) is append-only and is the source of truth:

| Entry | Amount |
|---|---|
| `DEPOSIT` | + initial capital (at opening and at each reset) |
| `BUY` | − notional |
| `SELL` | + notional |
| `FEE` | − commission (one entry per fill) |

Each entry stores the running `balance_after`. The account's `cash_balance` is a cache of the ledger sum.

Positions:

- **Average cost** includes buy fees: `(old_qty × old_avg + notional + fee) / new_qty`.
- **Realized P&L on a sell** = `(fill price − average cost) × qty − sell fee`.
- **Unrealized P&L** = `(last close − average cost) × qty`, using the latest stored close.

The **equity curve** is rebuilt from the ledger and fills. It values holdings at each session's close and starts at the last session on or before the account opened or was last reset. Metrics use the methodology in [financial-methodology.md](financial-methodology.md).

### Reconciliation

`GET /paper/accounts/{id}/reconcile` (the *Reconcile* button) checks four things:

1. The ledger sum equals the cached cash balance.
2. Net filled quantity per instrument equals each cached position.
3. No position is negative.
4. Cash is not negative.

It returns `ok` together with any differences.

## Cancel and reset

- **Cancel.** Only `PENDING` orders can be cancelled. Pending orders are processed first, so an order that already crossed cannot be cancelled retroactively. Cancelling releases its reserved cash.
- **Reset.** This requires typing the account name. It does the following:
  - cancels all pending orders;
  - clears positions;
  - starts a new **epoch** with a fresh `DEPOSIT` of the initial capital.

  History is never deleted. Orders, fills and ledger rows of earlier epochs are kept and can be exported from Reports (*all epochs*). Current views and metrics show the current epoch only.

## Not simulated

- Corporate actions on held positions: splits, bonuses and dividends are **not** applied to paper positions.
- Partial fills, queue position, market depth and liquidity limits.
- Order types beyond market and limit (stop orders, bracket orders, after-hours sessions).
- Taxes and exchange charges beyond the configured fee.
- Intraday bar-by-bar limit evaluation. After submission, limit orders are checked against daily bars only.
- Margin, leverage and short selling.

Every action (submit, reject, cancel, reset) is written to the audit log and shown on the Overview activity feed.
