"""ORM models. Import everything here so Alembic autogenerate sees the full metadata."""

from app.models.market import DataFetchLog, Instrument, MarketBar, ProviderHealth
from app.models.ml import ModelPrediction, ModelRegistry
from app.models.paper import PaperAccount, PaperLedgerEntry, PaperOrder, PaperPosition, PaperTrade
from app.models.portfolio import Portfolio, PortfolioPosition
from app.models.research import (
    BacktestRun,
    BacktestTrade,
    Strategy,
    StrategyVersion,
    Watchlist,
    WatchlistItem,
)
from app.models.system import AuditLog, JobRun
from app.models.user import User

__all__ = [
    "AuditLog",
    "BacktestRun",
    "BacktestTrade",
    "DataFetchLog",
    "Instrument",
    "JobRun",
    "MarketBar",
    "ModelPrediction",
    "ModelRegistry",
    "PaperAccount",
    "PaperLedgerEntry",
    "PaperOrder",
    "PaperPosition",
    "PaperTrade",
    "Portfolio",
    "PortfolioPosition",
    "ProviderHealth",
    "Strategy",
    "StrategyVersion",
    "User",
    "Watchlist",
    "WatchlistItem",
]
