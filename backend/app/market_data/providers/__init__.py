"""Provider registry. Instruments are bound to one provider; there is no silent cross-provider fallback."""

from __future__ import annotations

from app.core.errors import ProviderError
from app.market_data.providers.alpha_vantage import AlphaVantageProvider
from app.market_data.providers.base import MarketDataProvider, Quote, SearchHit
from app.market_data.providers.yfinance_provider import YFinanceProvider

_registry: dict[str, MarketDataProvider] = {
    "yfinance": YFinanceProvider(),
    "alpha_vantage": AlphaVantageProvider(),
}


def get_provider(name: str) -> MarketDataProvider:
    p = _registry.get(name)
    if p is None:
        raise ProviderError(f"Unknown provider {name!r}")
    if not p.enabled:
        raise ProviderError(f"Provider {name!r} is not configured", code="provider_disabled")
    return p


def all_providers() -> dict[str, MarketDataProvider]:
    return dict(_registry)


def register_provider(provider: MarketDataProvider) -> None:
    """Used by tests to install deterministic fake providers."""
    _registry[provider.name] = provider


__all__ = ["MarketDataProvider", "Quote", "SearchHit", "all_providers", "get_provider", "register_provider"]
