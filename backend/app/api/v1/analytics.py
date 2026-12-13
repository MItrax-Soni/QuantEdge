"""Portfolios, optimization and risk analytics."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.core.middleware import expensive_limit
from app.market_data import service as md
from app.models import PaperAccount, Portfolio, PortfolioPosition
from app.paper_trading import service as paper
from app.portfolio import optimizer as opt
from app.quant import performance as perf
from app.risk import measures as rm
from app.risk import service as risk

router = APIRouter(tags=["portfolio", "risk"])


class PositionIn(BaseModel):
    instrument_id: int
    quantity: float = Field(gt=0, le=1e12)
    average_price: float | None = Field(None, gt=0)


class PortfolioIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_currency: Literal["INR", "USD"]
    positions: list[PositionIn] = Field(default_factory=list, max_length=50)


class BoundIn(BaseModel):
    min: float = Field(0.0, ge=0, le=1)
    max: float = Field(1.0, ge=0, le=1)


class OptimizeIn(BaseModel):
    instrument_ids: list[int] = Field(min_length=1, max_length=25)
    objective: Literal["equal_weight", "min_variance", "max_sharpe", "mean_variance"] = "min_variance"
    expected_return_method: Literal["historical_mean", "shrunk_mean", "user"] = "shrunk_mean"
    user_expected_returns: dict[int, float] | None = None
    covariance_method: Literal["sample", "ledoit_wolf"] = "ledoit_wolf"
    lookback_days: int = Field(1095, ge=180, le=3650)
    max_weight: float = Field(1.0, gt=0, le=1)
    min_weight: float = Field(0.0, ge=0, lt=1)
    bounds: dict[int, BoundIn] | None = None
    risk_free_rate: float = Field(0.0, ge=-0.05, le=0.5)
    risk_aversion: float = Field(3.0, gt=0, le=100)
    frontier_points: int = Field(25, ge=0, le=60)
    bootstrap_draws: int = Field(60, ge=0, le=300)


class RiskIn(BaseModel):
    weights: dict[int, float] | None = None
    portfolio_id: int | None = None
    paper_account_id: int | None = None
    lookback_days: int = Field(730, ge=120, le=3650)
    confidence: float = Field(0.95, gt=0.5, lt=1)
    horizon: int = Field(1, ge=1, le=20)
    benchmark_id: int | None = None

    @model_validator(mode="after")
    def _one_source(self):
        if sum(x is not None for x in (self.weights, self.portfolio_id, self.paper_account_id)) != 1:
            raise ValueError("Provide exactly one of weights, portfolio_id or paper_account_id")
        return self


class ReturnsRiskIn(BaseModel):
    instrument_id: int
    lookback_days: int = Field(730, ge=120, le=3650)
    confidence: float = Field(0.95, gt=0.5, lt=1)
    horizon: int = Field(1, ge=1, le=20)


# ------------------------------------------------------------------ portfolios
def _owned_portfolio(db, user_id: int, pid: int) -> Portfolio:
    p = db.get(Portfolio, pid)
    if p is None or p.user_id != user_id:
        raise NotFoundError(f"Portfolio {pid} not found")
    return p


def _portfolio_out(p: Portfolio) -> dict:
    return {
        "id": p.id, "name": p.name, "base_currency": p.base_currency, "created_at": p.created_at,
        "positions": [{"instrument_id": x.instrument_id, "quantity": str(x.quantity), "average_price": str(x.average_price) if x.average_price else None}
                      for x in p.positions],
    }


def _set_positions(db, p: Portfolio, positions: list[PositionIn]) -> None:
    ids = [x.instrument_id for x in positions]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("Each instrument may appear only once")
    for x in positions:
        inst = md.get_instrument(db, x.instrument_id)
        if inst.currency != p.base_currency:
            raise ValidationFailed(f"{inst.symbol} is in {inst.currency}; portfolio base currency is {p.base_currency} (no FX conversion)")
        if inst.asset_type == "index":
            raise ValidationFailed("Indices cannot be held as positions")
    p.positions.clear()
    db.flush()
    for x in positions:
        p.positions.append(PortfolioPosition(instrument_id=x.instrument_id, quantity=Decimal(str(x.quantity)),
                                             average_price=Decimal(str(x.average_price)) if x.average_price else None))


@router.get("/portfolios")
def list_portfolios(user: CurrentUser, db: DB) -> list[dict]:
    return [_portfolio_out(p) for p in db.execute(select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.created_at)).scalars()]


@router.post("/portfolios", status_code=201)
def create_portfolio(body: PortfolioIn, user: CurrentUser, db: DB) -> dict:
    p = Portfolio(user_id=user.id, name=body.name.strip(), base_currency=body.base_currency)
    db.add(p)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("A portfolio with that name already exists") from e
    _set_positions(db, p, body.positions)
    db.commit()
    db.refresh(p)
    return _portfolio_out(p)


@router.put("/portfolios/{portfolio_id}")
def update_portfolio(portfolio_id: int, body: PortfolioIn, user: CurrentUser, db: DB) -> dict:
    p = _owned_portfolio(db, user.id, portfolio_id)
    if body.base_currency != p.base_currency:
        raise ValidationFailed("Base currency cannot be changed")
    p.name = body.name.strip()
    _set_positions(db, p, body.positions)
    db.commit()
    db.refresh(p)
    return _portfolio_out(p)


@router.delete("/portfolios/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: int, user: CurrentUser, db: DB) -> Response:
    db.delete(_owned_portfolio(db, user.id, portfolio_id))
    db.commit()
    return Response(status_code=204)


def _valued_weights(db, holdings: list[tuple[int, Decimal]]) -> tuple[dict[int, float], float, list[dict]]:
    rows, total = [], 0.0
    for iid, qty in holdings:
        inst = md.get_instrument(db, iid)
        bars = md.require_bars(db, inst, None, None, min_rows=1)
        px = float(bars["close"].iloc[-1])
        val = px * float(qty)
        total += val
        rows.append({"instrument_id": iid, "symbol": inst.symbol, "sector": inst.sector, "quantity": float(qty), "price": px,
                     "price_as_of": bars.index[-1].date().isoformat(), "value": val})
    if total <= 0:
        raise ValidationFailed("Portfolio has no positive market value")
    for r in rows:
        r["weight"] = r["value"] / total
    return {r["instrument_id"]: r["weight"] for r in rows}, total, rows


@router.get("/portfolios/{portfolio_id}/allocation")
def portfolio_allocation(portfolio_id: int, user: CurrentUser, db: DB) -> dict:
    p = _owned_portfolio(db, user.id, portfolio_id)
    if not p.positions:
        return {"portfolio_id": p.id, "currency": p.base_currency, "total_value": 0, "positions": []}
    _, total, rows = _valued_weights(db, [(x.instrument_id, x.quantity) for x in p.positions])
    return {"portfolio_id": p.id, "currency": p.base_currency, "total_value": total, "valuation": "last completed session close", "positions": rows}


@router.get("/portfolios/{portfolio_id}/risk", dependencies=[Depends(expensive_limit)])
def portfolio_risk(portfolio_id: int, user: CurrentUser, db: DB, confidence: float = 0.95, horizon: int = 1, lookback_days: int = 730) -> dict:
    return _analyze(db, user, RiskIn(portfolio_id=portfolio_id, confidence=confidence, horizon=horizon, lookback_days=lookback_days))


# ------------------------------------------------------------------ optimizer
@router.post("/portfolios/optimize", dependencies=[Depends(expensive_limit)])
def optimize(body: OptimizeIn, user: CurrentUser, db: DB) -> dict:
    ids = list(dict.fromkeys(body.instrument_ids))
    insts = [md.get_instrument(db, i) for i in ids]
    if any(i.asset_type == "index" for i in insts):
        raise ValidationFailed("Indices are not investable; select equities or ETFs")
    rets, ppy = risk.aligned_returns(db, insts, body.lookback_days)
    bounds = []
    for i in ids:
        b = (body.bounds or {}).get(i)
        lo, hi = (b.min, b.max) if b else (body.min_weight, body.max_weight)
        bounds.append((lo, min(hi, body.max_weight)))
    user_mu = {str(k): v for k, v in (body.user_expected_returns or {}).items()} if body.expected_return_method == "user" else None
    try:
        inp = opt.estimate(rets, ppy, body.expected_return_method, body.covariance_method, user_mu)
        w = opt.optimize(inp, body.objective, bounds, body.risk_free_rate, body.risk_aversion)
        eq_ok = all(lo - 1e-9 <= 1 / len(ids) <= hi + 1e-9 for lo, hi in bounds)
        w_eq = np.full(len(ids), 1 / len(ids))
        frontier = opt.efficient_frontier(inp, bounds, body.frontier_points) if body.frontier_points and len(ids) > 1 else []
        boot = (opt.bootstrap_weights(rets, ppy, body.expected_return_method, body.covariance_method, body.objective, bounds,
                                      body.risk_free_rate, body.risk_aversion, body.bootstrap_draws)
                if body.bootstrap_draws and body.objective != "equal_weight" and len(ids) > 1 else {"draws": 0})
    except ValueError as e:
        raise ValidationFailed(str(e)) from e
    sym = [i.symbol for i in insts]
    corr = rets.corr().to_numpy()
    f = perf.finite_or_none
    asset_vol = np.sqrt(np.diag(inp.cov))
    return {
        "currency": insts[0].currency,
        "objective": body.objective,
        "assets": [{"instrument_id": i.id, "symbol": i.symbol, "sector": i.sector, "weight": float(w[k]),
                    "expected_return": f(inp.mu[k]), "volatility": f(asset_vol[k]), "bounds": list(bounds[k])} for k, i in enumerate(insts)],
        "portfolio": {k: f(v) for k, v in opt.portfolio_stats(w, inp, body.risk_free_rate).items()},
        "equal_weight_baseline": ({"weights": [float(x) for x in w_eq], **{k: f(v) for k, v in opt.portfolio_stats(w_eq, inp, body.risk_free_rate).items()}}
                                  if eq_ok else {"error": "equal weight violates the supplied bounds"}),
        "frontier": frontier,
        "correlation": {"symbols": sym, "matrix": [[f(x) for x in row] for row in corr]},
        "estimation_risk": boot,
        "assumptions": {
            "returns": "daily simple returns of adjusted closes, aligned on common sessions",
            "observations": int(len(rets)),
            "window": {"start": rets.index[0].date().isoformat(), "end": rets.index[-1].date().isoformat()},
            "periods_per_year": ppy,
            "expected_returns": body.expected_return_method,
            "covariance": body.covariance_method,
            "constraints": "long-only, fully invested (weights sum to 1), per-asset bounds",
            "risk_free_rate": body.risk_free_rate,
            "risk_aversion": body.risk_aversion if body.objective == "mean_variance" else None,
            "warning": "Expected returns and covariances are estimated from history and are highly uncertain; optimized weights are sensitive to them (see estimation_risk).",
        },
    }


# ------------------------------------------------------------------ risk
def _analyze(db, user, body: RiskIn) -> dict:
    thresholds = (user.preferences or {}).get("risk_thresholds")
    value = None
    source: dict
    if body.weights is not None:
        weights = body.weights
        source = {"type": "weights"}
    elif body.portfolio_id is not None:
        p = _owned_portfolio(db, user.id, body.portfolio_id)
        if not p.positions:
            raise ValidationFailed("Portfolio has no positions")
        weights, value, _ = _valued_weights(db, [(x.instrument_id, x.quantity) for x in p.positions])
        source = {"type": "portfolio", "id": p.id, "name": p.name}
    else:
        acct = paper.get_account(db, user.id, body.paper_account_id)  # type: ignore[arg-type]
        held = [(int(x["instrument_id"]), Decimal(x["quantity"])) for x in paper.positions_view(db, acct) if Decimal(x["quantity"]) > 0]
        if not held:
            raise ValidationFailed("Paper account has no open positions")
        weights, value, _ = _valued_weights(db, held)
        source = {"type": "paper_account", "id": acct.id, "name": acct.name, "note": "Risk of the invested (non-cash) portion"}
    out = risk.analyze(db, weights, lookback_days=body.lookback_days, confidence=body.confidence, horizon=body.horizon,
                       benchmark_id=body.benchmark_id, portfolio_value=value, thresholds=thresholds)
    out["source"] = source
    out["generated_at"] = datetime.now().astimezone().isoformat()
    return out


@router.post("/risk/analyze", dependencies=[Depends(expensive_limit)])
def risk_analyze(body: RiskIn, user: CurrentUser, db: DB) -> dict:
    return _analyze(db, user, body)


def _single_returns(db, body: ReturnsRiskIn):
    inst = md.get_instrument(db, body.instrument_id)
    rets, _ = risk.aligned_returns(db, [inst], body.lookback_days)
    return inst, rets.iloc[:, 0]


@router.post("/risk/var")
def risk_var(body: ReturnsRiskIn, user: CurrentUser, db: DB) -> dict:
    inst, r = _single_returns(db, body)
    nv, _ = rm.parametric_var_normal(r, body.confidence, body.horizon)
    tv, _, df = rm.parametric_var_student_t(r, body.confidence, body.horizon)
    f = perf.finite_or_none
    return {"instrument_id": inst.id, "confidence": body.confidence, "horizon": body.horizon, "observations": len(r),
            "historical": f(rm.historical_var(r, body.confidence, body.horizon)), "parametric_normal": f(nv), "parametric_student_t": f(tv),
            "student_t_df": f(df), "sign_convention": "positive loss fraction", "note": "VaR is not the maximum possible loss."}


@router.post("/risk/cvar")
def risk_cvar(body: ReturnsRiskIn, user: CurrentUser, db: DB) -> dict:
    inst, r = _single_returns(db, body)
    _, nes = rm.parametric_var_normal(r, body.confidence, body.horizon)
    _, tes, _ = rm.parametric_var_student_t(r, body.confidence, body.horizon)
    f = perf.finite_or_none
    return {"instrument_id": inst.id, "confidence": body.confidence, "horizon": body.horizon, "observations": len(r),
            "historical": f(rm.historical_cvar(r, body.confidence, body.horizon)), "parametric_normal": f(nes), "parametric_student_t": f(tes),
            "definition": "mean loss in the tail at or beyond VaR", "sign_convention": "positive loss fraction"}


@router.get("/overview")
def overview(user: CurrentUser, db: DB) -> dict:
    """Aggregated workstation overview: paper accounts, recent backtests/models, risk alerts and activity."""
    from app.models import AuditLog, BacktestRun, JobRun, ModelRegistry

    accounts = []
    alerts = []
    thresholds = (user.preferences or {}).get("risk_thresholds")
    for acct in db.execute(select(PaperAccount).where(PaperAccount.user_id == user.id)).scalars():
        s = paper.account_summary(db, acct)
        accounts.append({k: s[k] for k in ("id", "name", "base_currency", "equity", "cash_balance", "total_pnl", "initial_capital")})
        held = [(int(x["instrument_id"]), Decimal(x["quantity"])) for x in s["positions"] if Decimal(x["quantity"]) > 0]
        if held:
            try:
                w, value, _ = _valued_weights(db, held)
                r = risk.analyze(db, w, lookback_days=365, thresholds=thresholds)
                alerts += [{**a, "source": f"Paper: {acct.name}"} for a in r["alerts"]]
            except Exception as e:  # surfaced, not swallowed
                alerts.append({"metric": "risk_unavailable", "message": f"Risk check for {acct.name} unavailable: {getattr(e, 'message', e)}", "source": f"Paper: {acct.name}"})
    backtests = list(db.execute(select(BacktestRun).where(BacktestRun.user_id == user.id).order_by(BacktestRun.created_at.desc()).limit(5)).scalars())
    models = list(db.execute(select(ModelRegistry).where(ModelRegistry.user_id == user.id).order_by(ModelRegistry.created_at.desc()).limit(5)).scalars())
    activity = list(db.execute(select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.created_at.desc()).limit(10)).scalars())
    jobs = list(db.execute(select(JobRun).where(JobRun.user_id == user.id).order_by(JobRun.created_at.desc()).limit(10)).scalars())
    return {
        "paper_accounts": accounts,
        "risk_alerts": alerts,
        "recent_backtests": [{"id": b.id, "name": b.name, "status": b.status, "currency": b.currency, "created_at": b.created_at,
                              "total_return": (b.metrics or {}).get("total_return"), "sharpe": (b.metrics or {}).get("sharpe"),
                              "max_drawdown": (b.metrics or {}).get("max_drawdown")} for b in backtests],
        "models": [{"id": m.id, "name": m.name, "status": m.status, "target": m.target, "horizon": m.horizon, "is_promoted": m.is_promoted,
                    "model_type": m.model_type, "metrics": (m.metrics or {}).get("model"), "baselines": (m.metrics or {}).get("baselines")} for m in models],
        "activity": [{"action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "created_at": a.created_at} for a in activity],
        "jobs": [{"id": j.id, "kind": j.kind, "status": j.status, "message": j.message, "error": j.error, "created_at": j.created_at} for j in jobs],
    }
