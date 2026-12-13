"""Market-data ingestion, storage and retrieval with provenance and freshness.

Workflow (brief §4.2): resolve instrument → provider adapter → fetch with retries → normalize →
validate → upsert → record provenance (data_fetch_log) and provider health → expose.

Only *completed* sessions are stored: an in-progress daily bar is never persisted, so no partial-day data can
leak into signals or features.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ProviderError
from app.market_data import calendars
from app.market_data.providers import get_provider
from app.market_data.validation import validate_bars
from app.models import DataFetchLog, Instrument, MarketBar, ProviderHealth

log = logging.getLogger("quantedge.market_data")

DEFAULT_HISTORY_YEARS = 12
REFETCH_COOLDOWN = timedelta(minutes=15)


@dataclass
class FetchOutcome:
    fetched: bool
    status: str  # ok | partial | error | skipped
    rows_upserted: int = 0
    error: str | None = None
    issues: list | None = None
    needs_rebase: bool = False


def _adjustment_basis_changed(db: Session, instrument: Instrument, df: pd.DataFrame) -> bool:
    """True when the provider's adjusted-close basis differs from what is stored for overlapping sessions.

    Yahoo re-bases the *entire* adjusted history after each dividend / split. If that happened, an incremental
    upsert would leave older rows on the previous basis (a fake return at the seam), so a full re-fetch is needed.
    """
    if df.empty or df["adj_close"].isna().all():
        return False
    stored = db.execute(
        select(MarketBar.session_date, MarketBar.close, MarketBar.adj_close).where(
            MarketBar.instrument_id == instrument.id,
            MarketBar.interval == "1d",
            MarketBar.session_date.in_(list(df["session_date"])),
        )
    ).all()
    if not stored:
        return False
    by_date = {r.session_date: r for r in df.itertuples(index=False)}
    for sd, close, adj in stored:
        new = by_date.get(sd)
        if new is None or adj is None or close is None or not np.isfinite(new.adj_close) or new.close <= 0:
            continue
        old_f, new_f = float(adj) / float(close), float(new.adj_close) / float(new.close)
        if old_f > 0 and abs(new_f / old_f - 1) > 1e-5:
            return True
    return False


def _d(x: float | None) -> Decimal | None:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return Decimal(str(round(float(x), 6)))


def bar_range(db: Session, instrument_id: int, interval: str = "1d") -> tuple[date | None, date | None, int]:
    row = db.execute(
        select(func.min(MarketBar.session_date), func.max(MarketBar.session_date), func.count(MarketBar.id)).where(
            MarketBar.instrument_id == instrument_id, MarketBar.interval == interval
        )
    ).one()
    return row[0], row[1], int(row[2])


def _record_health(db: Session, provider: str, ok: bool, error: str | None = None) -> None:
    h = db.get(ProviderHealth, provider)
    if h is None:
        h = ProviderHealth(provider=provider, status="unknown", consecutive_failures=0)
        db.add(h)
    now = datetime.now(UTC)
    if ok:
        h.status, h.last_success_at, h.consecutive_failures = "ok", now, 0
    else:
        h.consecutive_failures = (h.consecutive_failures or 0) + 1
        h.status = "down" if h.consecutive_failures >= 3 else "degraded"
        h.last_error_at, h.last_error = now, (error or "")[:2000]


def _upsert(db: Session, instrument: Instrument, df: pd.DataFrame, provider: str, adjustment_status: str) -> int:
    if df.empty:
        return 0
    now = datetime.now(UTC)
    rows = []
    for r in df.itertuples(index=False):
        rows.append(
            {
                "instrument_id": instrument.id,
                "interval": "1d",
                "ts": calendars.session_open_utc(instrument.exchange, r.session_date),
                "session_date": r.session_date,
                "open": _d(r.open),
                "high": _d(r.high),
                "low": _d(r.low),
                "close": _d(r.close),
                "adj_close": _d(r.adj_close),
                "volume": int(r.volume) if np.isfinite(r.volume) else 0,
                "provider": provider,
                "adjustment_status": adjustment_status,
                "quality_flags": list(r.quality_flags) or None,
                "fetched_at": now,
            }
        )
    dialect = db.get_bind().dialect.name
    ins = pg_insert(MarketBar) if dialect == "postgresql" else sqlite_insert(MarketBar)
    update_cols = ["open", "high", "low", "close", "adj_close", "volume", "provider", "adjustment_status", "quality_flags", "fetched_at", "session_date"]
    for i in range(0, len(rows), 1000):
        stmt = ins.values(rows[i : i + 1000])
        stmt = stmt.on_conflict_do_update(
            index_elements=["instrument_id", "interval", "ts"],
            set_={c: getattr(stmt.excluded, c) for c in update_cols},
        )
        db.execute(stmt)
    return len(rows)


def ingest(db: Session, instrument: Instrument, start: date, end: date, *, check_basis: bool = False) -> FetchOutcome:
    """Fetch [start, end] from the instrument's provider, validate and upsert. Commits.

    With ``check_basis`` the fetched overlap is compared with stored adjustment factors first; on a change
    nothing is written and ``needs_rebase`` is returned so the caller re-fetches the whole history.
    """
    provider = get_provider(instrument.provider)
    last_done = calendars.last_completed_session(instrument.exchange)
    end = min(end, last_done)
    entry = DataFetchLog(
        instrument_id=instrument.id, provider=provider.name, interval="1d", requested_start=start, requested_end=end
    )
    if start > end:
        return FetchOutcome(fetched=False, status="skipped")
    try:
        raw = provider.fetch_daily(instrument.provider_symbol, start, end)
        raw = raw[raw["session_date"] <= last_done]  # never store an in-progress session
        clean, rep = validate_bars(raw, instrument.exchange)
        if check_basis and _adjustment_basis_changed(db, instrument, clean):
            db.rollback()
            return FetchOutcome(True, "ok", 0, None, None, needs_rebase=True)
        adj_status = "unadjusted_with_adj_close" if provider.supports_adjusted_close else "unadjusted_only"
        n = _upsert(db, instrument, clean, provider.name, adj_status)
        entry.status = "error" if rep.rows_in == 0 else rep.status
        entry.rows_received, entry.rows_upserted, entry.rows_rejected = rep.rows_in, n, rep.rows_rejected
        entry.quality_issues = rep.issues[:200] or None
        if rep.rows_in == 0:
            entry.error_message = "Provider returned no rows for the requested range"
        if not clean.empty:
            entry.provider_last_bar_ts = calendars.session_open_utc(instrument.exchange, clean["session_date"].iloc[-1])
        _record_health(db, provider.name, ok=True)
        db.add(entry)
        db.commit()
        return FetchOutcome(True, entry.status, n, entry.error_message, rep.issues)
    except ProviderError as e:
        db.rollback()
        entry.status, entry.error_message = "error", f"{e.message}: {e.details}" if e.details else e.message
        db.add(entry)
        _record_health(db, provider.name, ok=False, error=entry.error_message)
        db.commit()
        log.warning("ingest failed for %s: %s", instrument.provider_symbol, entry.error_message)
        return FetchOutcome(True, "error", 0, entry.error_message)


def ensure_history(db: Session, instrument: Instrument, start: date | None = None, *, force: bool = False) -> FetchOutcome:
    """Make sure bars exist from ``start`` through the last completed session, fetching only what is missing."""
    start = start or (date.today() - timedelta(days=365 * DEFAULT_HISTORY_YEARS))
    last_done = calendars.last_completed_session(instrument.exchange)
    lo, hi, n = bar_range(db, instrument.id)

    if not force:
        recent = db.execute(
            select(DataFetchLog)
            .where(DataFetchLog.instrument_id == instrument.id)
            .order_by(DataFetchLog.fetched_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if recent is not None:
            fetched_at = recent.fetched_at if recent.fetched_at.tzinfo else recent.fetched_at.replace(tzinfo=UTC)
            if datetime.now(UTC) - fetched_at < REFETCH_COOLDOWN and (n > 0 or recent.status == "error"):
                return FetchOutcome(False, "skipped")

    outcomes: list[FetchOutcome] = []
    if n == 0:
        outcomes.append(ingest(db, instrument, start, last_done))
    else:
        assert lo is not None and hi is not None
        if start < lo - timedelta(days=7):
            outcomes.append(ingest(db, instrument, start, lo - timedelta(days=1)))
        if hi < last_done or force:
            # Small overlap so late provider revisions / adjustments are picked up.
            inc = ingest(db, instrument, hi - timedelta(days=7), last_done, check_basis=True)
            if inc.needs_rebase:
                log.info("adjustment basis changed for %s; re-fetching full history", instrument.provider_symbol)
                inc = ingest(db, instrument, min(lo, start), last_done)
            outcomes.append(inc)
    if not outcomes:
        return FetchOutcome(False, "skipped")
    errs = [o for o in outcomes if o.status == "error"]
    return FetchOutcome(
        True,
        "error" if errs and len(errs) == len(outcomes) else ("partial" if errs else outcomes[-1].status),
        sum(o.rows_upserted for o in outcomes),
        errs[0].error if errs else None,
    )


def load_bars(db: Session, instrument_id: int, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Daily bars as floats indexed by session_date (ascending), incl. split/dividend adjusted OHLC.

    ``adj_factor = adj_close / close`` (1.0 when the provider has no adjusted close). Adjusted OHLC are
    the raw prices multiplied by the same factor, so signals and simulated fills use one consistent basis.
    """
    q = select(
        MarketBar.session_date, MarketBar.open, MarketBar.high, MarketBar.low, MarketBar.close, MarketBar.adj_close, MarketBar.volume
    ).where(MarketBar.instrument_id == instrument_id, MarketBar.interval == "1d")
    if start:
        q = q.where(MarketBar.session_date >= start)
    if end:
        q = q.where(MarketBar.session_date <= end)
    rows = db.execute(q.order_by(MarketBar.session_date)).all()
    cols = ["session_date", "open", "high", "low", "close", "adj_close", "volume"]
    df = pd.DataFrame(rows, columns=cols)
    if df.empty:
        return pd.DataFrame(columns=[*cols[1:], "adj_factor", "adj_open", "adj_high", "adj_low"]).rename_axis("session_date")
    for c in ["open", "high", "low", "close", "adj_close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    df["volume"] = df["volume"].astype(float)
    df["session_date"] = pd.to_datetime(df["session_date"])
    df = df.set_index("session_date")
    factor = (df["adj_close"] / df["close"]).replace([np.inf, -np.inf], np.nan)
    df["adj_factor"] = factor.ffill().bfill().fillna(1.0)
    df["adj_close"] = df["close"] * df["adj_factor"]
    df["adj_open"] = df["open"] * df["adj_factor"]
    df["adj_high"] = df["high"] * df["adj_factor"]
    df["adj_low"] = df["low"] * df["adj_factor"]
    return df


def freshness(db: Session, instrument: Instrument) -> dict:
    lo, hi, n = bar_range(db, instrument.id)
    last_done = calendars.last_completed_session(instrument.exchange)
    last_fetch = db.execute(
        select(DataFetchLog).where(DataFetchLog.instrument_id == instrument.id).order_by(DataFetchLog.fetched_at.desc()).limit(1)
    ).scalar_one_or_none()
    last_ok = db.execute(
        select(DataFetchLog.fetched_at)
        .where(DataFetchLog.instrument_id == instrument.id, DataFetchLog.status.in_(["ok", "partial"]))
        .order_by(DataFetchLog.fetched_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    try:
        provider = get_provider(instrument.provider)
        policy = provider.adjustment_policy
    except ProviderError:
        policy = "provider not configured"
    return {
        "provider": instrument.provider,
        "provider_symbol": instrument.provider_symbol,
        "adjustment_policy": policy,
        "bar_count": n,
        "first_session": lo.isoformat() if lo else None,
        "last_session": hi.isoformat() if hi else None,
        "last_completed_exchange_session": last_done.isoformat(),
        "is_stale": hi is None or hi < last_done,
        "last_fetch_at": last_fetch.fetched_at.isoformat() if last_fetch else None,
        "last_fetch_status": last_fetch.status if last_fetch else None,
        "last_fetch_error": last_fetch.error_message if last_fetch and last_fetch.status == "error" else None,
        "last_successful_fetch_at": last_ok.isoformat() if last_ok else None,
        "timezone": str(calendars.exchange_tz(instrument.exchange)),
    }


def get_instrument(db: Session, instrument_id: int) -> Instrument:
    inst = db.get(Instrument, instrument_id)
    if inst is None:
        raise NotFoundError(f"Instrument {instrument_id} not found")
    return inst


def require_bars(db: Session, instrument: Instrument, start: date | None = None, end: date | None = None, min_rows: int = 1) -> pd.DataFrame:
    """Ensure data is present (fetching if needed) and return it; raise a clear error if unavailable."""
    out = ensure_history(db, instrument, start=start - timedelta(days=10) if start else None)
    df = load_bars(db, instrument.id, start, end)
    if len(df) < min_rows:
        msg = f"Insufficient market data for {instrument.symbol} ({len(df)} bars, need {min_rows})"
        if out.status == "error" and out.error:
            msg += f"; provider error: {out.error}"
        raise ProviderError(msg, code="insufficient_data", status_code=422)
    return df
