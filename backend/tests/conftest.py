"""Test fixtures.

Tests never touch the network: a deterministic *test-only* provider (``fake``) generates synthetic bars on real
exchange calendars. Set TEST_DATABASE_URL to run against PostgreSQL (e.g. the docker ``quantedge_test`` DB);
the default is a temporary SQLite file.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

TMP = Path(__file__).parent / ".tmp"
TMP.mkdir(exist_ok=True)
os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", f"sqlite:///{(TMP / 'test.db').as_posix()}"))
os.environ["ARTIFACT_DIR"] = str(TMP / "artifacts")
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256"
os.environ["EXPENSIVE_RATE_LIMIT_PER_MINUTE"] = "1000"

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.core.middleware import limiter  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, set_engine  # noqa: E402
from app.jobs import runner  # noqa: E402
from app.market_data import calendars  # noqa: E402
from app.market_data.providers import register_provider  # noqa: E402
from app.market_data.providers.base import BAR_COLUMNS, MarketDataProvider, Quote  # noqa: E402
from app.models import Instrument  # noqa: E402

runner.SYNC_MODE = True


class FakeProvider(MarketDataProvider):
    """Deterministic geometric random walk per symbol on the exchange calendar. TEST USE ONLY."""

    name = "fake"
    adjustment_policy = "synthetic test data"
    supports_adjusted_close = True

    def __init__(self):
        self.calls = 0
        self.quote_override: dict[str, Quote] = {}
        self.fail_symbols: set[str] = set()

    def _path(self, symbol: str) -> pd.DataFrame:
        exch = "NSE" if symbol.endswith(".NS") or symbol.startswith("^NSE") else "NYSE"
        sess = calendars.sessions(exch, date(2012, 1, 2), date.today())
        seed = int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        r = rng.normal(0.0004, 0.015, len(sess))
        close = 100 * np.exp(np.cumsum(r))
        open_ = close * np.exp(rng.normal(0, 0.004, len(sess)))
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, len(sess))))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, len(sess))))
        vol = rng.integers(100_000, 1_000_000, len(sess))
        return pd.DataFrame({"session_date": [s.date() for s in sess], "open": open_, "high": high, "low": low, "close": close,
                             "adj_close": close, "volume": vol})

    def fetch_daily(self, provider_symbol, start, end):
        self.calls += 1
        if provider_symbol in self.fail_symbols:
            from app.core.errors import ProviderError

            raise ProviderError("simulated outage")
        df = self._path(provider_symbol)
        return df[(df.session_date >= start) & (df.session_date <= end)][BAR_COLUMNS].reset_index(drop=True)

    def get_quote(self, provider_symbol):
        if provider_symbol in self.quote_override:
            return self.quote_override[provider_symbol]
        df = self._path(provider_symbol)
        return Quote(price=float(df.close.iloc[-1]), timestamp=datetime.now(UTC), source="fake:last")


FAKE = FakeProvider()
register_provider(FAKE)


@pytest.fixture(scope="session")
def engine():
    url = get_settings().database_url
    if url.startswith("sqlite"):
        db_file = TMP / "test.db"
        if db_file.exists():
            db_file.unlink()
    eng = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _clean(engine):
    limiter.reset()
    FAKE.quote_override.clear()
    FAKE.fail_symbols.clear()
    yield
    with engine.begin() as conn:
        for t in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f'DELETE FROM "{t.name}"'))


@pytest.fixture
def db(engine):
    s = SessionLocal()
    yield s
    s.close()


def make_instrument(db, symbol="AAA", exchange="NYSE", country="US", currency="USD", asset_type="equity", provider_symbol=None, **kw) -> Instrument:
    inst = Instrument(symbol=symbol, company_name=f"{symbol} Test Corp", exchange=exchange, country=country, currency=currency,
                      asset_type=asset_type, provider="fake", provider_symbol=provider_symbol or symbol, **kw)
    db.add(inst)
    db.commit()
    return inst


@pytest.fixture
def us_universe(db):
    a = make_instrument(db, "AAA")
    b = make_instrument(db, "BBB")
    c = make_instrument(db, "CCC")
    bench = make_instrument(db, "SPX", asset_type="index", provider_symbol="^GSPC", is_benchmark=True)
    return {"a": a, "b": b, "c": c, "bench": bench}


@pytest.fixture
def client(engine):
    from app.main import create_app

    app = create_app(run_lifespan=False)
    with TestClient(app) as c:
        yield c


def register(client, email="alice@example.com", password="password-123", market="US") -> dict:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "display_name": email.split("@")[0], "default_market": market})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def days_ago(n: int) -> date:
    return date.today() - timedelta(days=n)
