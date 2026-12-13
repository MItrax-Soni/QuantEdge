from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select

from app.api.deps import DB, CurrentUser
from app.core.errors import NotFoundError, ProviderError, ValidationFailed
from app.core.middleware import expensive_limit
from app.db.session import SessionLocal
from app.indicators import core as ind
from app.jobs.runner import JobContext, create_job, submit
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.instrument_seed import default_benchmark
from app.market_data.providers import get_provider
from app.market_data.snapshots import snapshots
from app.models import Instrument
from app.quant import performance as perf
from app.schemas.common import Accepted, InstrumentCreateIn, InstrumentOut

router = APIRouter(tags=["markets"])

MarketQ = Query(None, pattern="^(IN|US)$")


def _f(x) -> float | None:
    return perf.finite_or_none(x)


# ------------------------------------------------------------------ markets
@router.get("/markets/overview")
def markets_overview(user: CurrentUser, db: DB, market: str | None = MarketQ) -> dict:
    market = market or user.default_market
    exchanges = calendars.COUNTRY_EXCHANGES[market]
    statuses = [asdict(calendars.market_status(e)) for e in exchanges]
    insts = list(db.execute(select(Instrument).where(Instrument.country == market, Instrument.is_active)).scalars())
    snaps = snapshots(db, insts)
    indices = [
        {"instrument": InstrumentOut.model_validate(i).model_dump(), "snapshot": snaps[i.id]}
        for i in insts
        if i.asset_type == "index"
    ]
    # Movers: only instruments whose stored data is current for the same latest session.
    eq = [i for i in insts if i.asset_type != "index" and snaps[i.id].get("has_data")]
    latest = max((snaps[i.id]["last_session"] for i in eq), default=None)
    current = [i for i in eq if snaps[i.id]["last_session"] == latest and snaps[i.id].get("change_pct") is not None]
    ranked = sorted(current, key=lambda i: snaps[i.id]["change_pct"], reverse=True)

    def row(i: Instrument) -> dict:
        return {"instrument": InstrumentOut.model_validate(i).model_dump(), "snapshot": snaps[i.id]}

    return {
        "market": market,
        "currency": calendars.COUNTRY_CURRENCY[market],
        "sessions": statuses,
        "indices": indices,
        "movers": {
            "session": latest,
            "universe_size": len([i for i in insts if i.asset_type != "index"]),
            "instruments_with_current_data": len(current),
            "basis": "Computed from stored daily bars of the QuantEdge instrument universe only — not the full exchange.",
            "gainers": [row(i) for i in ranked[:5] if snaps[i.id]["change_pct"] > 0],
            "losers": [row(i) for i in reversed(ranked[-5:]) if snaps[i.id]["change_pct"] < 0],
        },
    }


@router.get("/markets/universe")
def market_universe(
    user: CurrentUser,
    db: DB,
    market: str | None = MarketQ,
    exchange: str | None = Query(None, pattern="^(NSE|BSE|NYSE|NASDAQ)$"),
    asset_type: str | None = Query(None, pattern="^(equity|etf|index)$"),
    q: str = Query("", max_length=60),
) -> list[dict]:
    """Instrument master with latest stored snapshot (no live quotes)."""
    stmt = select(Instrument).where(Instrument.is_active, Instrument.country == (market or user.default_market))
    if exchange:
        stmt = stmt.where(Instrument.exchange == exchange)
    if asset_type:
        stmt = stmt.where(Instrument.asset_type == asset_type)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Instrument.symbol.ilike(like), Instrument.company_name.ilike(like)))
    insts = list(db.execute(stmt.order_by(Instrument.asset_type.desc(), Instrument.symbol).limit(300)).scalars())
    snaps = snapshots(db, insts)
    return [{"instrument": InstrumentOut.model_validate(i).model_dump(), "snapshot": snaps[i.id]} for i in insts]


@router.get("/markets/indices")
def market_indices(user: CurrentUser, db: DB, market: str | None = MarketQ) -> list[dict]:
    q = select(Instrument).where(Instrument.asset_type == "index")
    if market:
        q = q.where(Instrument.country == market)
    insts = list(db.execute(q).scalars())
    snaps = snapshots(db, insts)
    return [{"instrument": InstrumentOut.model_validate(i).model_dump(), "snapshot": snaps[i.id]} for i in insts]


@router.post("/markets/refresh", response_model=Accepted, status_code=202, dependencies=[Depends(expensive_limit)])
def refresh_market(user: CurrentUser, db: DB, market: str = Query(..., pattern="^(IN|US)$"), indices_only: bool = False) -> Accepted:
    """Background job: bring stored daily bars up to date for every instrument of a market."""
    q = select(Instrument.id).where(Instrument.country == market, Instrument.is_active)
    if indices_only:
        q = q.where(Instrument.asset_type == "index")
    ids = list(db.execute(q).scalars())
    job = create_job(db, user.id, "ingest", "market", None)
    job.message = f"Refreshing {len(ids)} {market} instruments"
    db.commit()

    def work(ctx: JobContext) -> None:
        failures = []
        for k, iid in enumerate(ids):
            with SessionLocal() as s:
                inst = s.get(Instrument, iid)
                if inst is None:
                    continue
                out = md.ensure_history(s, inst)
                if out.status == "error":
                    failures.append(f"{inst.provider_symbol}: {out.error}")
            ctx.progress((k + 1) / max(len(ids), 1), f"{k + 1}/{len(ids)} instruments processed")
        if failures:
            ctx.progress(1.0, f"{len(ids) - len(failures)}/{len(ids)} refreshed; {len(failures)} failed: " + "; ".join(failures[:3]))
            if len(failures) == len(ids):
                raise ProviderError("All instrument refreshes failed", details=failures[:5])

    submit(job.id, work)
    return Accepted(job_id=job.id, entity_id=0, status="queued", detail={"instruments": len(ids)})


# ------------------------------------------------------------------ instruments
@router.get("/instruments/search", response_model=list[InstrumentOut])
def search_instruments(
    user: CurrentUser,
    db: DB,
    q: str = Query("", max_length=60),
    market: str | None = MarketQ,
    exchange: str | None = Query(None, pattern="^(NSE|BSE|NYSE|NASDAQ)$"),
    asset_type: str | None = Query(None, pattern="^(equity|etf|index)$"),
    limit: int = Query(25, ge=1, le=200),
) -> list[Instrument]:
    stmt = select(Instrument).where(Instrument.is_active)
    term = q.strip()
    if term:
        like = f"%{term}%"
        stmt = stmt.where(or_(Instrument.symbol.ilike(like), Instrument.company_name.ilike(like), Instrument.provider_symbol.ilike(like)))
    if market:
        stmt = stmt.where(Instrument.country == market)
    if exchange:
        stmt = stmt.where(Instrument.exchange == exchange)
    if asset_type:
        stmt = stmt.where(Instrument.asset_type == asset_type)
    rows = list(db.execute(stmt.limit(500)).scalars())
    up = term.upper()
    rows.sort(key=lambda i: (i.symbol.upper() != up, not i.symbol.upper().startswith(up), i.asset_type == "index", i.symbol))
    return rows[:limit]


@router.get("/instruments/batch", response_model=list[InstrumentOut])
def instruments_batch(user: CurrentUser, db: DB, ids: str = Query(..., max_length=2000, pattern=r"^\d+(,\d+)*$")) -> list[Instrument]:
    """Metadata for a list of instrument ids (used to label ids in tables)."""
    wanted = [int(x) for x in ids.split(",")][:200]
    return list(db.execute(select(Instrument).where(Instrument.id.in_(wanted))).scalars())


@router.get("/instruments/provider-search", dependencies=[Depends(expensive_limit)])
def provider_search(user: CurrentUser, db: DB, q: str = Query(..., min_length=1, max_length=60)) -> list[dict]:
    """Search the provider for instruments not yet in the QuantEdge master."""
    hits = get_provider("yfinance").search(q, limit=10)
    known = {
        p for (p,) in db.execute(select(Instrument.provider_symbol).where(Instrument.provider_symbol.in_([h.provider_symbol for h in hits])))
    }
    return [
        {
            "provider_symbol": h.provider_symbol,
            "name": h.name,
            "exchange": h.exchange,
            "asset_type": h.asset_type,
            "already_added": h.provider_symbol in known,
        }
        for h in hits
    ]


@router.post("/instruments", response_model=InstrumentOut, status_code=201, dependencies=[Depends(expensive_limit)])
def add_instrument(body: InstrumentCreateIn, user: CurrentUser, db: DB) -> Instrument:
    """Add an instrument to the master after verifying the provider actually returns history for it."""
    existing = db.execute(select(Instrument).where(Instrument.provider == "yfinance", Instrument.provider_symbol == body.provider_symbol)).scalar_one_or_none()
    if existing:
        return existing
    country = "IN" if body.exchange in {"NSE", "BSE"} else "US"
    suffix_ok = (
        (body.exchange == "NSE" and body.provider_symbol.endswith(".NS"))
        or (body.exchange == "BSE" and body.provider_symbol.endswith(".BO"))
        or (country == "US" and "." not in body.provider_symbol.replace("-", ""))
        or (country == "US" and body.provider_symbol.count(".") == 1 and len(body.provider_symbol.split(".")[1]) == 1)
    )
    if not suffix_ok:
        raise ValidationFailed("Provider symbol does not match the selected exchange (NSE → .NS, BSE → .BO)")
    symbol = body.provider_symbol.split(".")[0] if country == "IN" else body.provider_symbol
    inst = Instrument(
        symbol=symbol.upper(),
        company_name=body.company_name,
        exchange=body.exchange,
        country=country,
        currency=calendars.COUNTRY_CURRENCY[country],
        asset_type=body.asset_type,
        provider="yfinance",
        provider_symbol=body.provider_symbol,
    )
    db.add(inst)
    db.commit()
    out = md.ensure_history(db, inst, start=date.today() - timedelta(days=365 * 5))
    _, _, n = md.bar_range(db, inst.id)
    if n == 0:
        inst.is_active = False
        db.commit()
        raise ProviderError(f"Provider returned no usable history for {body.provider_symbol}; instrument not activated", details={"error": out.error})
    return inst


@router.get("/instruments/{instrument_id}")
def get_instrument(instrument_id: int, user: CurrentUser, db: DB) -> dict:
    inst = md.get_instrument(db, instrument_id)
    return {
        "instrument": InstrumentOut.model_validate(inst).model_dump(),
        "freshness": md.freshness(db, inst),
        "market_status": asdict(calendars.market_status(inst.exchange)),
        "snapshot": snapshots(db, [inst])[inst.id],
    }


def _history_frame(db, inst: Instrument, start: date | None, end: date | None) -> tuple[pd.DataFrame, dict]:
    outcome = md.ensure_history(db, inst)
    df = md.load_bars(db, inst.id, start, end)
    fresh = md.freshness(db, inst)
    if outcome.status == "error":
        fresh["refresh_error"] = outcome.error
    if df.empty:
        raise ProviderError(
            f"No stored data for {inst.provider_symbol} and the provider could not supply it",
            details={"provider_error": outcome.error, "freshness": fresh},
        )
    return df, fresh


@router.get("/instruments/{instrument_id}/history")
def instrument_history(
    instrument_id: int,
    user: CurrentUser,
    db: DB,
    start: date | None = None,
    end: date | None = None,
    adjusted: bool = Query(False, description="Return total-return adjusted OHLC instead of provider OHLC"),
) -> dict:
    inst = md.get_instrument(db, instrument_id)
    start = start or date.today() - timedelta(days=365 * 2)
    df, fresh = _history_frame(db, inst, start, end)
    o, h, l, c = ("adj_open", "adj_high", "adj_low", "adj_close") if adjusted else ("open", "high", "low", "close")
    bars = [
        {
            "date": d.date().isoformat(),
            "open": round(r[o], 4),
            "high": round(r[h], 4),
            "low": round(r[l], 4),
            "close": round(r[c], 4),
            "adj_close": round(r["adj_close"], 4),
            "volume": int(r["volume"]),
        }
        for d, r in df.iterrows()
    ]
    return {
        "instrument_id": inst.id,
        "interval": "1d",
        "price_basis": "total_return_adjusted" if adjusted else "provider_ohlc_split_adjusted",
        "currency": inst.currency,
        "timezone": str(calendars.exchange_tz(inst.exchange)),
        "bars": bars,
        "freshness": fresh,
    }


def _parse_indicator_specs(spec: str) -> list[tuple[str, list[float]]]:
    out = []
    for part in [p for p in spec.split(",") if p.strip()][:12]:
        name, *args = part.strip().split(":")
        name = name.lower()
        if name not in ind.INDICATOR_CATALOG:
            raise ValidationFailed(f"Unknown indicator {name!r}", details={"allowed": sorted(ind.INDICATOR_CATALOG)})
        try:
            nums = [float(a) for a in args]
        except ValueError as e:
            raise ValidationFailed(f"Invalid parameters for {name}") from e
        out.append((name, nums))
    return out


def _series(s: pd.Series, idx: pd.Index) -> list:
    s = s.reindex(idx)
    return [None if not np.isfinite(v) else round(float(v), 6) for v in s.to_numpy(dtype=float)]


@router.get("/instruments/{instrument_id}/indicators")
def instrument_indicators(
    instrument_id: int,
    user: CurrentUser,
    db: DB,
    names: str = Query("sma:20,sma:50,rsi:14", max_length=400, description="Comma list name[:p1[:p2...]]"),
    start: date | None = None,
    end: date | None = None,
    adjusted: bool = False,
) -> dict:
    inst = md.get_instrument(db, instrument_id)
    specs = _parse_indicator_specs(names)
    full, fresh = _history_frame(db, inst, None, end)  # full history avoids warm-up artifacts
    o, h, l, c = ("adj_open", "adj_high", "adj_low", "adj_close") if adjusted else ("open", "high", "low", "close")
    start = start or date.today() - timedelta(days=365 * 2)
    idx = full.loc[pd.Timestamp(start) :].index
    ppy = calendars.sessions_per_year(inst.exchange)
    results = []
    try:
        for name, a in specs:
            ia = [int(x) for x in a]
            if name == "sma":
                n = ia[0] if ia else 20
                results.append({"key": f"sma_{n}", "name": f"SMA({n})", "overlay": True, "series": {"value": _series(ind.sma(full[c], n), idx)}})
            elif name == "ema":
                n = ia[0] if ia else 20
                results.append({"key": f"ema_{n}", "name": f"EMA({n})", "overlay": True, "series": {"value": _series(ind.ema(full[c], n), idx)}})
            elif name == "bollinger":
                n, k = (ia[0] if a else 20), (a[1] if len(a) > 1 else 2.0)
                b = ind.bollinger(full[c], n, k)
                results.append({"key": f"bb_{n}_{k}", "name": f"Bollinger({n},{k})", "overlay": True,
                                "series": {col: _series(b[col], idx) for col in ["upper", "middle", "lower"]}})
            elif name == "rsi":
                n = ia[0] if ia else 14
                results.append({"key": f"rsi_{n}", "name": f"RSI({n})", "overlay": False, "series": {"value": _series(ind.rsi(full[c], n), idx)}})
            elif name == "macd":
                f_, s_, g_ = (ia + [12, 26, 9][len(ia):])[:3]
                m = ind.macd(full[c], f_, s_, g_)
                results.append({"key": f"macd_{f_}_{s_}_{g_}", "name": f"MACD({f_},{s_},{g_})", "overlay": False,
                                "series": {col: _series(m[col], idx) for col in ["macd", "signal", "hist"]}})
            elif name == "atr":
                n = ia[0] if ia else 14
                results.append({"key": f"atr_{n}", "name": f"ATR({n})", "overlay": False, "series": {"value": _series(ind.atr(full[h], full[l], full[c], n), idx)}})
            elif name == "stochastic":
                k_, d_ = (ia + [14, 3][len(ia):])[:2]
                st = ind.stochastic(full[h], full[l], full[c], k_, d_)
                results.append({"key": f"stoch_{k_}_{d_}", "name": f"Stochastic({k_},{d_})", "overlay": False,
                                "series": {"k": _series(st["k"], idx), "d": _series(st["d"], idx)}})
            elif name == "obv":
                results.append({"key": "obv", "name": "OBV", "overlay": False, "series": {"value": _series(ind.obv(full[c], full["volume"]), idx)}})
            elif name == "volatility":
                n = ia[0] if ia else 20
                v = ind.rolling_volatility(ind.simple_returns(full["adj_close"]), n, ppy)
                results.append({"key": f"vol_{n}", "name": f"Realized vol {n}d (ann.)", "overlay": False, "series": {"value": _series(v, idx)}})
    except ValueError as e:
        raise ValidationFailed(str(e)) from e
    return {
        "instrument_id": inst.id,
        "dates": [d.date().isoformat() for d in idx],
        "price_basis": "total_return_adjusted" if adjusted else "provider_ohlc_split_adjusted",
        "indicators": results,
        "warmup_note": "Indicators are computed on full stored history; values are null until each lookback window is filled.",
        "freshness": fresh,
    }


@router.get("/instruments/{instrument_id}/analytics")
def instrument_analytics(
    instrument_id: int,
    user: CurrentUser,
    db: DB,
    benchmark_id: int | None = None,
    years: int = Query(3, ge=1, le=15),
    vol_window: int = Query(20, ge=5, le=252),
) -> dict:
    """Return / volatility panels and benchmark comparison on the total-return adjusted basis."""
    inst = md.get_instrument(db, instrument_id)
    start = date.today() - timedelta(days=int(365.25 * years))
    full, fresh = _history_frame(db, inst, None, None)
    bench = md.get_instrument(db, benchmark_id) if benchmark_id else default_benchmark(db, inst.country)
    ppy = calendars.sessions_per_year(inst.exchange)
    px = full["adj_close"]
    rets = ind.simple_returns(px)
    window = full.loc[pd.Timestamp(start) :].index
    vol = ind.rolling_volatility(rets, vol_window, ppy)
    out: dict = {
        "instrument_id": inst.id,
        "periods_per_year": ppy,
        "dates": [d.date().isoformat() for d in window],
        "daily_return": _series(rets, window),
        "rolling_volatility": _series(vol, window),
        "drawdown": _series(perf.drawdown_series(px.loc[window]), window),
        "cumulative_return": _series(px.loc[window] / px.loc[window].iloc[0] - 1, window) if len(window) else [],
        "freshness": fresh,
    }
    stats: dict = {}
    for label, yrs in [("1y", 1), ("3y", 3), ("5y", 5)]:
        s0 = pd.Timestamp(date.today() - timedelta(days=int(365.25 * yrs)))
        seg = px.loc[s0:]
        if len(seg) > 20 and (seg.index[0] - s0).days < 15:
            r = seg.pct_change().dropna()
            stats[label] = {
                "total_return": _f(perf.total_return(seg)),
                "cagr": _f(perf.cagr(float(seg.iloc[0]), float(seg.iloc[-1]), perf.years_between(seg.index[0].date(), seg.index[-1].date()))),
                "annualized_volatility": _f(perf.annualized_volatility(r, ppy)),
                "sharpe_rf0": _f(perf.sharpe_ratio(r, ppy)),
                "max_drawdown": _f(perf.max_drawdown(seg)),
            }
    out["stats"] = stats
    if bench is not None and bench.id != inst.id:
        if bench.currency != inst.currency:
            out["benchmark"] = {"error": "Benchmark currency differs; comparison skipped (no FX conversion)."}
        else:
            try:
                bdf = md.require_bars(db, bench, start - timedelta(days=10), None, min_rows=20)
                bpx = bdf["adj_close"].reindex(bdf.index.union(window)).ffill().reindex(window)
                brets = bpx.pct_change()
                joined = pd.concat([rets.reindex(window), brets], axis=1).dropna()
                beta, _ = perf.beta_alpha(joined.iloc[:, 0], joined.iloc[:, 1], ppy)
                out["benchmark"] = {
                    "instrument": InstrumentOut.model_validate(bench).model_dump(),
                    "cumulative_return": _series(bpx / bpx.dropna().iloc[0] - 1, window),
                    "beta": _f(beta),
                    "correlation": _f(joined.iloc[:, 0].corr(joined.iloc[:, 1])) if len(joined) > 2 else None,
                    "alignment": "Benchmark closes carried forward onto the instrument's sessions where calendars differ.",
                }
            except ProviderError as e:
                out["benchmark"] = {"error": e.message}
    return out


@router.get("/instruments/{instrument_id}/intraday", dependencies=[Depends(expensive_limit)])
def instrument_intraday(
    instrument_id: int,
    user: CurrentUser,
    db: DB,
    interval: Literal["1m", "5m", "15m", "30m", "60m"] = "5m",
    period: Literal["1d", "5d"] = "5d",
) -> dict:
    """Recent intraday bars with session-anchored VWAP. Provider-delayed; not stored."""
    inst = md.get_instrument(db, instrument_id)
    provider = get_provider(inst.provider)
    if not hasattr(provider, "fetch_intraday"):
        raise ValidationFailed("Intraday data is not supported for this instrument's provider")
    df = provider.fetch_intraday(inst.provider_symbol, interval, period)
    if df.empty:
        raise ProviderError(f"No intraday data returned for {inst.provider_symbol}")
    tz = str(calendars.exchange_tz(inst.exchange))
    session = df["ts"].dt.tz_convert(tz).dt.date
    v = ind.vwap(df["high"], df["low"], df["close"], df["volume"].astype(float), session)
    return {
        "instrument_id": inst.id,
        "interval": interval,
        "timezone": tz,
        "source": f"{provider.name} intraday (provider-delayed, not stored)",
        "bars": [
            {"ts": t.isoformat(), "open": float(o), "high": float(h), "low": float(lo), "close": float(c), "volume": int(vol),
             "vwap": None if not np.isfinite(w) else round(float(w), 4)}
            for t, o, h, lo, c, vol, w in zip(df["ts"], df["open"], df["high"], df["low"], df["close"], df["volume"], v, strict=False)
        ],
    }


@router.post("/instruments/{instrument_id}/refresh", dependencies=[Depends(expensive_limit)])
def refresh_instrument(instrument_id: int, user: CurrentUser, db: DB) -> dict:
    inst = md.get_instrument(db, instrument_id)
    out = md.ensure_history(db, inst, force=True)
    if out.status == "error" and md.bar_range(db, inst.id)[2] == 0:
        raise ProviderError(out.error or "Refresh failed")
    return {"status": out.status, "rows_upserted": out.rows_upserted, "error": out.error, "freshness": md.freshness(db, inst)}


def get_instrument_or_404(db, instrument_id: int) -> Instrument:
    inst = db.get(Instrument, instrument_id)
    if inst is None:
        raise NotFoundError("Instrument not found")
    return inst
