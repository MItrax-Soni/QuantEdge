"""OHLCV validation.

Hard failures (row rejected): non-positive / non-finite prices, OHLC inconsistency, negative volume,
duplicate session dates (later rows dropped).
Soft flags (row kept, flagged): abnormal close-to-close jump, adjustment-factor change (split/dividend event),
zero volume, and calendar mismatches (bar on a non-session day / missing expected sessions).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from app.market_data import calendars

JUMP_THRESHOLD = 0.25  # |close/prev_close - 1| above this is flagged for review
FACTOR_CHANGE_THRESHOLD = 0.02


@dataclass
class ValidationReport:
    rows_in: int = 0
    rows_rejected: int = 0
    issues: list[dict] = field(default_factory=list)

    def add(self, kind: str, session: date | None, detail: str, severity: str = "warning") -> None:
        self.issues.append(
            {"kind": kind, "session_date": session.isoformat() if session else None, "detail": detail, "severity": severity}
        )

    @property
    def status(self) -> str:
        if any(i["severity"] == "error" for i in self.issues):
            return "partial"
        return "ok"


def validate_bars(df: pd.DataFrame, exchange: str) -> tuple[pd.DataFrame, ValidationReport]:
    rep = ValidationReport(rows_in=len(df))
    if df.empty:
        return df.assign(quality_flags=[[] for _ in range(0)]), rep

    df = df.copy().sort_values("session_date").reset_index(drop=True)
    flags: list[list[str]] = [[] for _ in range(len(df))]
    reject = np.zeros(len(df), dtype=bool)

    dup = df.duplicated(subset=["session_date"], keep="first").to_numpy()
    for i in np.where(dup)[0]:
        rep.add("duplicate", df.at[i, "session_date"], "duplicate session row dropped", "error")
    reject |= dup

    prices = df[["open", "high", "low", "close"]].astype(float)
    nonfinite = ~np.isfinite(prices.to_numpy()).all(axis=1)
    nonpos = (prices.to_numpy() <= 0).any(axis=1)
    hi_bad = prices["high"] < prices[["open", "close", "low"]].max(axis=1) - 1e-9
    lo_bad = prices["low"] > prices[["open", "close", "high"]].min(axis=1) + 1e-9
    vol = df["volume"].astype(float)
    neg_vol = (vol < 0).to_numpy()

    for mask, kind, msg in [
        (nonfinite, "non_finite_price", "missing or non-finite price"),
        (nonpos & ~nonfinite, "non_positive_price", "price <= 0"),
        (hi_bad.to_numpy() & ~nonfinite, "high_inconsistent", "high < max(open, close, low)"),
        (lo_bad.to_numpy() & ~nonfinite, "low_inconsistent", "low > min(open, close, high)"),
        (neg_vol, "negative_volume", "volume < 0"),
    ]:
        for i in np.where(mask & ~reject)[0]:
            rep.add(kind, df.at[i, "session_date"], msg, "error")
        reject |= mask

    # Soft checks on the rows that survive.
    keep_idx = np.where(~reject)[0]
    closes = prices["close"].to_numpy()
    adj = df["adj_close"].astype(float).to_numpy()
    prev = None
    for i in keep_idx:
        if prev is not None:
            jump = closes[i] / closes[prev] - 1
            if abs(jump) > JUMP_THRESHOLD:
                flags[i].append("abnormal_jump")
                rep.add("abnormal_jump", df.at[i, "session_date"], f"close moved {jump:+.1%} vs previous session")
            if np.isfinite(adj[i]) and np.isfinite(adj[prev]) and closes[i] > 0 and closes[prev] > 0:
                f_now, f_prev = adj[i] / closes[i], adj[prev] / closes[prev]
                if f_prev > 0 and abs(f_now / f_prev - 1) > FACTOR_CHANGE_THRESHOLD:
                    flags[i].append("adjustment_event")
                    rep.add("adjustment_event", df.at[i, "session_date"], "adjustment factor changed (split/dividend)", "info")
        if vol.iloc[i] == 0:
            flags[i].append("zero_volume")
        prev = i

    # Calendar cross-check (informational: calendars can lag ad-hoc closures).
    kept_dates = [df.at[i, "session_date"] for i in keep_idx]
    if kept_dates:
        try:
            expected = {d.date() for d in calendars.sessions(exchange, kept_dates[0], kept_dates[-1])}
            got = set(kept_dates)
            for d in sorted(got - expected):
                i = int(df.index[df["session_date"] == d][0])
                flags[i].append("non_calendar_session")
                rep.add("non_calendar_session", d, "provider bar on a day the exchange calendar marks closed", "info")
            missing = sorted(expected - got)
            if missing:
                rep.add(
                    "missing_sessions",
                    None,
                    f"{len(missing)} calendar session(s) without a provider bar, e.g. {', '.join(m.isoformat() for m in missing[:5])}",
                    "info",
                )
        except ValueError:
            pass

    rep.rows_rejected = int(reject.sum())
    out = df.assign(quality_flags=flags)
    return out.loc[~reject].reset_index(drop=True), rep
