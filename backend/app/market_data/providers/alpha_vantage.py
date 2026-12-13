"""Alpha Vantage adapter (key-gated, disabled unless ALPHA_VANTAGE_API_KEY is set).

Uses the free ``TIME_SERIES_DAILY`` endpoint, which returns *unadjusted* prices only. Bars from this
provider therefore carry ``adj_close = NULL`` and adjustment status ``unadjusted_only``; QuantEdge never
silently mixes them with yfinance-adjusted series (an instrument is bound to exactly one provider).
"""

from __future__ import annotations

from datetime import date

import httpx
import pandas as pd

from app.core.config import get_settings
from app.core.errors import ProviderError
from app.market_data.providers.base import BAR_COLUMNS, MarketDataProvider

AV_URL = "https://www.alphavantage.co/query"


class AlphaVantageProvider(MarketDataProvider):
    name = "alpha_vantage"
    adjustment_policy = "unadjusted only (free tier); no adjusted close"
    supports_adjusted_close = False

    @property
    def enabled(self) -> bool:
        return bool(get_settings().alpha_vantage_api_key)

    def fetch_daily(self, provider_symbol: str, start: date, end: date) -> pd.DataFrame:
        key = get_settings().alpha_vantage_api_key
        if not key:
            raise ProviderError("Alpha Vantage is not configured (no API key)", code="provider_disabled")
        params = {"function": "TIME_SERIES_DAILY", "symbol": provider_symbol, "outputsize": "full", "apikey": key}
        try:
            r = httpx.get(AV_URL, params=params, timeout=30)
            r.raise_for_status()
            payload = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError("Alpha Vantage request failed", details={"cause": str(e)}) from e
        if "Note" in payload or "Information" in payload:
            raise ProviderError("Alpha Vantage rate limit or plan restriction", details={"message": payload.get("Note") or payload.get("Information")})
        series = payload.get("Time Series (Daily)")
        if not isinstance(series, dict):
            raise ProviderError("Alpha Vantage returned an unexpected payload", details={"keys": list(payload)[:5]})
        rows = []
        for d, v in series.items():
            sd = date.fromisoformat(d)
            if start <= sd <= end:
                rows.append(
                    {
                        "session_date": sd,
                        "open": float(v["1. open"]),
                        "high": float(v["2. high"]),
                        "low": float(v["3. low"]),
                        "close": float(v["4. close"]),
                        "adj_close": float("nan"),
                        "volume": int(float(v["5. volume"])),
                    }
                )
        df = pd.DataFrame(rows, columns=BAR_COLUMNS)
        return df.sort_values("session_date").reset_index(drop=True)
