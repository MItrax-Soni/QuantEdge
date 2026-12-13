"""Exchange calendars and market-session awareness.

NSE and BSE share the Bombay calendar (``XBOM``); NYSE and NASDAQ share ``XNYS``. Calendars come from the
``exchange_calendars`` package; their holiday lists can lag ad-hoc exchange closures, so provider bars are the
final word on which sessions traded and calendar gaps are flagged (not fabricated).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

EXCHANGE_CALENDAR = {"NSE": "XBOM", "BSE": "XBOM", "NYSE": "XNYS", "NASDAQ": "XNYS"}
EXCHANGE_TZ = {"NSE": "Asia/Kolkata", "BSE": "Asia/Kolkata", "NYSE": "America/New_York", "NASDAQ": "America/New_York"}
COUNTRY_EXCHANGES = {"IN": ["NSE", "BSE"], "US": ["NYSE", "NASDAQ"]}
COUNTRY_CURRENCY = {"IN": "INR", "US": "USD"}


def calendar_code(exchange: str) -> str:
    try:
        return EXCHANGE_CALENDAR[exchange.upper()]
    except KeyError as e:
        raise ValueError(f"Unsupported exchange: {exchange}") from e


def exchange_tz(exchange: str) -> ZoneInfo:
    return ZoneInfo(EXCHANGE_TZ[exchange.upper()])


@lru_cache(maxsize=8)
def get_calendar(code: str) -> xcals.ExchangeCalendar:
    return xcals.get_calendar(code, start="2000-01-03")


def sessions(exchange: str, start: date, end: date) -> pd.DatetimeIndex:
    cal = get_calendar(calendar_code(exchange))
    start_ts = max(pd.Timestamp(start), cal.first_session)
    end_ts = min(pd.Timestamp(end), cal.last_session)
    if start_ts > end_ts:
        return pd.DatetimeIndex([])
    return cal.sessions_in_range(start_ts, end_ts)


def last_completed_session(exchange: str, now: datetime | None = None) -> date:
    """Most recent session whose close is at or before ``now`` (UTC)."""
    cal = get_calendar(calendar_code(exchange))
    now = now or datetime.now(UTC)
    now_ts = pd.Timestamp(now).tz_convert("UTC") if pd.Timestamp(now).tzinfo else pd.Timestamp(now, tz="UTC")
    recent = cal.sessions_in_range(now_ts.normalize().tz_localize(None) - pd.Timedelta(days=20), now_ts.normalize().tz_localize(None))
    for s in reversed(recent):
        if cal.session_close(s) <= now_ts:
            return s.date()
    return recent[0].date()


def session_open_utc(exchange: str, session_date: date) -> datetime:
    cal = get_calendar(calendar_code(exchange))
    ts = pd.Timestamp(session_date)
    if cal.is_session(ts):
        return cal.session_open(ts).to_pydatetime()
    # Provider reported a bar on a day the calendar thinks is closed: use the regular open time.
    tz = exchange_tz(exchange)
    open_local = {"Asia/Kolkata": (9, 15), "America/New_York": (9, 30)}[str(tz)]
    return datetime(session_date.year, session_date.month, session_date.day, *open_local, tzinfo=tz).astimezone(UTC)


@dataclass
class MarketStatus:
    exchange: str
    calendar: str
    timezone: str
    is_open: bool
    local_time: str
    session_date: str | None
    next_open_utc: str | None
    next_close_utc: str | None
    last_completed_session: str


def market_status(exchange: str, now: datetime | None = None) -> MarketStatus:
    cal = get_calendar(calendar_code(exchange))
    now = now or datetime.now(UTC)
    now_ts = pd.Timestamp(now)
    if now_ts.tzinfo is None:
        now_ts = now_ts.tz_localize("UTC")
    tz = exchange_tz(exchange)
    is_open = bool(cal.is_open_on_minute(now_ts, ignore_breaks=True))
    session = cal.minute_to_session(now_ts, direction="next") if not is_open else cal.minute_to_session(now_ts)
    next_open = cal.next_open(now_ts) if not is_open else None
    next_close = cal.next_close(now_ts)
    return MarketStatus(
        exchange=exchange,
        calendar=calendar_code(exchange),
        timezone=str(tz),
        is_open=is_open,
        local_time=now_ts.tz_convert(str(tz)).isoformat(),
        session_date=session.date().isoformat() if is_open else None,
        next_open_utc=next_open.isoformat() if next_open is not None else None,
        next_close_utc=next_close.isoformat(),
        last_completed_session=last_completed_session(exchange, now).isoformat(),
    )


def is_market_open(exchange: str, now: datetime | None = None) -> bool:
    cal = get_calendar(calendar_code(exchange))
    now_ts = pd.Timestamp(now or datetime.now(UTC))
    if now_ts.tzinfo is None:
        now_ts = now_ts.tz_localize("UTC")
    return bool(cal.is_open_on_minute(now_ts, ignore_breaks=True))


def sessions_per_year(exchange: str, start: date | None = None, end: date | None = None) -> float:
    """Average number of trading sessions per calendar year for the exchange.

    Used as the annualization factor for daily returns instead of a blanket 252. Measured over the
    supplied range when it covers at least a year, otherwise over the trailing five complete years.
    """
    if start is None or end is None or (end - start).days < 365:
        end = date.today().replace(month=1, day=1) - timedelta(days=1)
        start = end.replace(year=end.year - 4, month=1, day=1)
    n = len(sessions(exchange, start, end))
    years = ((end - start).days + 1) / 365.25
    return round(n / years, 2) if years > 0 and n > 0 else 252.0
