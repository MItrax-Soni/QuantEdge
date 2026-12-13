"""Provider adapter interface. Adapters normalize provider payloads; they never fabricate data."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

BAR_COLUMNS = ["session_date", "open", "high", "low", "close", "adj_close", "volume"]


@dataclass(frozen=True)
class Quote:
    price: float
    timestamp: datetime  # UTC time of the observation reported by the provider
    source: str  # e.g. "yfinance:1m-bar-close"
    currency: str | None = None


@dataclass(frozen=True)
class SearchHit:
    provider_symbol: str
    name: str
    exchange: str  # canonical: NSE | BSE | NYSE | NASDAQ
    asset_type: str


class MarketDataProvider(ABC):
    name: str = "abstract"
    adjustment_policy: str = "unknown"
    supports_adjusted_close: bool = False

    @property
    def enabled(self) -> bool:
        return True

    @abstractmethod
    def fetch_daily(self, provider_symbol: str, start: date, end: date) -> pd.DataFrame:
        """Return daily bars with columns ``BAR_COLUMNS`` (session_date as ``date``), inclusive range.

        Raises ``ProviderError`` on failure. An empty frame means the provider returned no rows.
        """

    def get_quote(self, provider_symbol: str) -> Quote:  # pragma: no cover - optional capability
        raise NotImplementedError

    def search(self, query: str, limit: int = 10) -> list[SearchHit]:  # pragma: no cover - optional
        return []
