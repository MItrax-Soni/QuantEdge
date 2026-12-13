"""yfinance adapter (Yahoo Finance, unofficial).

Limitations surfaced to users: unofficial scraping API subject to Yahoo's terms (personal / research use),
undocumented rate limits, possible breaking changes, delayed (not real-time) quotes, and incomplete BSE
coverage. Bars are requested with ``auto_adjust=False``. Yahoo's OHLC are split-adjusted (but not
dividend-adjusted); ``Adj Close`` is additionally dividend-adjusted. Both are stored; the ratio gives a
consistent total-return adjustment factor. Yahoo re-bases adjusted history after corporate actions, which the
ingestion service detects and handles with a full re-fetch.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from app.core.config import get_settings
from app.core.errors import ProviderError
from app.market_data.providers.base import BAR_COLUMNS, MarketDataProvider, Quote, SearchHit

log = logging.getLogger("quantedge.providers.yfinance")

YAHOO_EXCHANGE_MAP = {
    "NSI": "NSE",
    "BSE": "BSE",
    "BOM": "BSE",
    "NYQ": "NYSE",
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NCM": "NASDAQ",
    "NAS": "NASDAQ",
    "PCX": "NYSE",  # NYSE Arca (ETFs) - shares the NYSE calendar
    "ASE": "NYSE",
}


class YFinanceProvider(MarketDataProvider):
    name = "yfinance"
    adjustment_policy = "OHLC split-adjusted by Yahoo; adj_close also dividend-adjusted (total-return basis)"
    supports_adjusted_close = True

    def _retry(self, fn, what: str):
        s = get_settings()
        last: Exception | None = None
        for attempt in range(1, s.provider_max_retries + 1):
            try:
                return fn()
            except ProviderError:
                raise
            except Exception as e:  # network / parsing / rate-limit errors from yfinance
                last = e
                log.warning("yfinance %s attempt %d failed: %s", what, attempt, e)
                if attempt < s.provider_max_retries:
                    time.sleep(s.provider_backoff_seconds * (2 ** (attempt - 1)))
        raise ProviderError(f"yfinance request failed after retries: {what}", details={"cause": str(last)})

    def fetch_daily(self, provider_symbol: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf

        def _do() -> pd.DataFrame:
            # yfinance's ``end`` is exclusive.
            return yf.download(
                provider_symbol,
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),
                interval="1d",
                auto_adjust=False,
                actions=False,
                progress=False,
                multi_level_index=False,
                threads=False,
            )

        raw = self._retry(_do, f"daily {provider_symbol}")
        if raw is None or raw.empty:
            return pd.DataFrame(columns=BAR_COLUMNS)
        df = raw.rename(
            columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj_close", "Volume": "volume"}
        )
        missing = {"open", "high", "low", "close", "volume"} - set(df.columns)
        if missing:
            raise ProviderError("yfinance payload missing columns", details={"missing": sorted(missing)})
        if "adj_close" not in df.columns:
            df["adj_close"] = float("nan")
        idx = pd.DatetimeIndex(df.index)
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        df = df.assign(session_date=[d.date() for d in idx]).reset_index(drop=True)
        df["volume"] = df["volume"].fillna(0)
        return df[BAR_COLUMNS]

    def get_quote(self, provider_symbol: str) -> Quote:
        """Latest observed price: close of the most recent 1-minute bar (provider-delayed)."""
        import yfinance as yf

        def _do() -> Quote:
            hist = yf.Ticker(provider_symbol).history(period="1d", interval="1m", auto_adjust=False)
            if hist is None or hist.empty:
                hist = yf.Ticker(provider_symbol).history(period="5d", interval="1m", auto_adjust=False)
            if hist is None or hist.empty:
                raise ProviderError(f"No intraday quote available for {provider_symbol}")
            last_ts = pd.Timestamp(hist.index[-1])
            last_ts = last_ts.tz_convert("UTC") if last_ts.tzinfo else last_ts.tz_localize("UTC")
            # A 1m bar's close is observed at bar start + 1 minute.
            observed = (last_ts + pd.Timedelta(minutes=1)).to_pydatetime()
            return Quote(price=float(hist["Close"].iloc[-1]), timestamp=observed, source="yfinance:1m-bar-close")

        return self._retry(_do, f"quote {provider_symbol}")

    def fetch_intraday(self, provider_symbol: str, interval: str = "5m", period: str = "5d") -> pd.DataFrame:
        """Recent intraday bars (not persisted). Columns: ts (UTC), open, high, low, close, volume."""
        import yfinance as yf

        if interval not in {"1m", "5m", "15m", "30m", "60m"}:
            raise ProviderError("Unsupported intraday interval")

        def _do() -> pd.DataFrame:
            return yf.Ticker(provider_symbol).history(period=period, interval=interval, auto_adjust=False)

        h = self._retry(_do, f"intraday {provider_symbol}")
        if h is None or h.empty:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
        idx = pd.DatetimeIndex(h.index)
        idx = idx.tz_convert("UTC") if idx.tz is not None else idx.tz_localize("UTC")
        out = pd.DataFrame(
            {"ts": idx, "open": h["Open"].to_numpy(), "high": h["High"].to_numpy(), "low": h["Low"].to_numpy(),
             "close": h["Close"].to_numpy(), "volume": h["Volume"].to_numpy()}
        )
        return out.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)

    def search(self, query: str, limit: int = 10) -> list[SearchHit]:
        import yfinance as yf

        def _do() -> list[SearchHit]:
            quotes = yf.Search(query, max_results=limit * 2, news_count=0).quotes or []
            hits = []
            for q in quotes:
                exch = YAHOO_EXCHANGE_MAP.get(str(q.get("exchange", "")).upper())
                qtype = str(q.get("quoteType", "")).upper()
                if not exch or qtype not in {"EQUITY", "ETF"}:
                    continue
                hits.append(
                    SearchHit(
                        provider_symbol=str(q["symbol"]),
                        name=str(q.get("longname") or q.get("shortname") or q["symbol"]),
                        exchange=exch,
                        asset_type="etf" if qtype == "ETF" else "equity",
                    )
                )
            return hits[:limit]

        return self._retry(_do, f"search {query!r}")


def utc_now() -> datetime:
    return datetime.now(UTC)
