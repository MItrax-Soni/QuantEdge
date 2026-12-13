from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.market_data import calendars
from app.market_data import service as md
from app.market_data.validation import validate_bars
from app.models import DataFetchLog, MarketBar
from app.portfolio import optimizer as opt
from tests.conftest import FAKE, make_instrument


def test_validation_rejects_bad_rows_and_flags_events():
    df = pd.DataFrame({
        "session_date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5), date(2024, 1, 8)],
        "open": [10, 10, 10, 10, -1, 10], "high": [11, 9, 11, 16, 11, 11], "low": [9, 9, 9, 9, 9, 9],
        "close": [10, 10, 10, 15, 10, 10], "adj_close": [10, 10, 10, 15, 10, 9.5], "volume": [1, 1, 1, 1, 1, -5],
    })
    clean, rep = validate_bars(df, "NYSE")
    kinds = {i["kind"] for i in rep.issues}
    assert {"high_inconsistent", "duplicate", "non_positive_price", "negative_volume", "abnormal_jump"} <= kinds
    assert rep.rows_rejected == 4
    assert list(clean["session_date"]) == [date(2024, 1, 2), date(2024, 1, 4)]


def test_ingest_is_idempotent_and_records_provenance(db):
    inst = make_instrument(db, "IDM")
    md.ensure_history(db, inst, force=True)
    n1 = db.query(MarketBar).filter_by(instrument_id=inst.id).count()
    md.ensure_history(db, inst, force=True)
    n2 = db.query(MarketBar).filter_by(instrument_id=inst.id).count()
    assert n1 == n2 > 1000  # upsert never duplicates instrument/time/interval rows
    logs = db.query(DataFetchLog).filter_by(instrument_id=inst.id).all()
    assert logs and all(lg.provider == "fake" for lg in logs)
    last = db.query(MarketBar).filter_by(instrument_id=inst.id).order_by(MarketBar.session_date.desc()).first()
    assert last.session_date <= calendars.last_completed_session("NYSE")  # never an in-progress session


def test_cooldown_avoids_refetch(db):
    inst = make_instrument(db, "CDN")
    md.ensure_history(db, inst)
    calls = FAKE.calls
    md.ensure_history(db, inst)
    assert FAKE.calls == calls


def test_adjustment_rebase_triggers_full_refetch(db, monkeypatch):
    inst = make_instrument(db, "ADJ")
    md.ensure_history(db, inst, force=True)
    orig = FAKE.fetch_daily

    def rebased(sym, start, end):
        df = orig(sym, start, end)
        df["adj_close"] = df["close"] * 0.98  # provider re-based history after a dividend
        return df

    monkeypatch.setattr(FAKE, "fetch_daily", rebased)
    md.ensure_history(db, inst, force=True)
    bars = md.load_bars(db, inst.id)
    assert np.allclose(bars["adj_factor"], 0.98)  # whole history on the new basis, no seam


def test_sessions_per_year_is_calendar_specific():
    nse, nyse = calendars.sessions_per_year("NSE"), calendars.sessions_per_year("NYSE")
    assert 240 < nse < 255 and 248 < nyse < 254 and nse != nyse


# ---------------------------------------------------------------- optimizer
def _inputs():
    mu = np.array([0.08, 0.12])
    cov = np.array([[0.04, 0.0], [0.0, 0.09]])
    return opt.Inputs(mu=mu, cov=cov, names=["a", "b"])


def test_min_variance_two_asset_analytic():
    inp = _inputs()
    w = opt.optimize(inp, "min_variance", [(0, 1), (0, 1)])
    # uncorrelated: w_a = σb² / (σa² + σb²)
    assert w[0] == pytest.approx(0.09 / 0.13, abs=1e-4)
    assert w.sum() == pytest.approx(1)


def test_max_sharpe_two_asset_analytic():
    inp = _inputs()
    w = opt.optimize(inp, "max_sharpe", [(0, 1), (0, 1)])
    raw = np.linalg.solve(inp.cov, inp.mu)
    assert w == pytest.approx(raw / raw.sum(), abs=1e-3)


def test_bounds_and_infeasibility():
    inp = _inputs()
    w = opt.optimize(inp, "max_sharpe", [(0, 0.3), (0, 1)])
    assert w[0] <= 0.3 + 1e-9
    with pytest.raises(ValueError):
        opt.optimize(inp, "min_variance", [(0, 0.3), (0, 0.3)])


def test_frontier_monotone():
    inp = _inputs()
    fr = opt.efficient_frontier(inp, [(0, 1), (0, 1)], 8)
    rets = [p["expected_return"] for p in fr]
    vols = [p["volatility"] for p in fr]
    assert rets == sorted(rets) and vols[-1] >= vols[0]


def test_settings_parse_comma_separated_cors_origins(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://app.example.com")
    assert Settings().cors_origins == ["http://localhost:3000", "https://app.example.com"]


def test_production_guard_rejects_dev_secrets(monkeypatch):
    import pytest

    from app.core.config import Settings

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET", "change-me")
    with pytest.raises(RuntimeError):
        Settings().assert_safe_for_production()
    monkeypatch.setenv("JWT_SECRET", "x" * 48)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    Settings().assert_safe_for_production()


def test_settings_pin_psycopg3_driver_for_hosted_postgres_urls(monkeypatch):
    from app.core.config import Settings

    for raw in ("postgres://u:p@db.example:5432/qe", "postgresql://u:p@db.example:5432/qe"):
        monkeypatch.setenv("DATABASE_URL", raw)
        assert Settings().database_url == "postgresql+psycopg://u:p@db.example:5432/qe"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///x.db")
    assert Settings().database_url == "sqlite:///x.db"
