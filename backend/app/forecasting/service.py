"""Model training jobs, registry, inference and outcome tracking."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailed
from app.db.session import SessionLocal
from app.features.builder import FEATURE_VERSION, FEATURES
from app.forecasting.models import DEFAULT_HYPERPARAMS, MODEL_TYPES, SEQUENCE_MODELS, make_model
from app.forecasting.pipeline import _predict, build_dataset, evaluate, task_for
from app.jobs.runner import JobContext, create_job, submit
from app.market_data import calendars
from app.market_data import service as md
from app.market_data.instrument_seed import default_benchmark
from app.models import Instrument, ModelPrediction, ModelRegistry
from app.services.audit import audit

log = logging.getLogger("quantedge.forecasting")

TARGETS = {"return", "direction", "volatility"}
HORIZONS = {1, 5, 20}


def _clean(v):
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    if isinstance(v, float | np.floating):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def validate_train_request(db: Session, req: dict) -> list[Instrument]:
    if req["model_type"] not in MODEL_TYPES:
        raise ValidationFailed(f"model_type must be one of {MODEL_TYPES}")
    if req["target"] not in TARGETS:
        raise ValidationFailed(f"target must be one of {sorted(TARGETS)}")
    if req["horizon"] not in HORIZONS:
        raise ValidationFailed(f"horizon must be one of {sorted(HORIZONS)} sessions")
    if req["target"] == "volatility" and req["horizon"] < 5:
        raise ValidationFailed("Volatility targets need a horizon of at least 5 sessions")
    ids = list(dict.fromkeys(req["instrument_ids"]))
    if not 1 <= len(ids) <= 10:
        raise ValidationFailed("Select between 1 and 10 instruments")
    insts = [md.get_instrument(db, i) for i in ids]
    if len({i.country for i in insts}) > 1:
        raise ValidationFailed("Pooled training requires instruments from a single market (India or US)")
    if any(i.asset_type == "index" for i in insts) and len(insts) > 1:
        raise ValidationFailed("Indices can only be modelled on their own")
    hp = dict(DEFAULT_HYPERPARAMS[req["model_type"]])
    for k, v in (req.get("hyperparams") or {}).items():
        if k not in hp:
            raise ValidationFailed(f"Unknown hyper-parameter {k!r} for {req['model_type']}")
        hp[k] = v
    req["hyperparams"] = hp
    return insts


def create_training(db: Session, user_id: int, req: dict) -> ModelRegistry:
    insts = validate_train_request(db, req)
    prev = db.execute(
        select(func.max(ModelRegistry.version)).where(
            ModelRegistry.user_id == user_id, ModelRegistry.model_type == req["model_type"], ModelRegistry.target == req["target"],
            ModelRegistry.horizon == req["horizon"],
        )
    ).scalar()
    name = req.get("name") or f"{req['model_type']} · {req['target']} {req['horizon']}d · {', '.join(i.symbol for i in insts)}"
    row = ModelRegistry(
        user_id=user_id,
        name=name[:160],
        model_type=req["model_type"],
        version=(prev or 0) + 1,
        target=req["target"],
        horizon=req["horizon"],
        feature_version=FEATURE_VERSION,
        instrument_ids=[i.id for i in insts],
        config={
            "hyperparams": req["hyperparams"],
            "seed": req.get("seed", 42),
            "n_folds": req.get("n_folds", 5),
            "start_date": (req.get("start_date") or (date.today() - timedelta(days=365 * 10))).isoformat(),
            "end_date": (req.get("end_date") or date.today()).isoformat(),
            "features": FEATURES,
            "split": "expanding walk-forward, 50% initial train, purge = horizon sessions",
        },
        status="queued",
    )
    db.add(row)
    db.flush()
    job = create_job(db, user_id, "train_model", "model", row.id)
    row.job_id = job.id
    audit(db, user_id, "model.train", "model", row.id, model_type=row.model_type)
    db.commit()
    submit(job.id, lambda ctx, mid=row.id: run_training(mid, ctx))
    return row


def _load_frames(db: Session, insts: list[Instrument], start: date, end: date) -> tuple[dict[int, pd.DataFrame], pd.Series | None, float]:
    frames = {}
    for inst in insts:
        frames[inst.id] = md.require_bars(db, inst, start, end, min_rows=400)
    bench = default_benchmark(db, insts[0].country)
    bench_close = None
    if bench is not None and bench.id not in frames:
        try:
            bench_close = md.require_bars(db, bench, start, end, min_rows=100)["adj_close"]
        except Exception as e:  # benchmark features fall back to zeros and this is recorded
            log.warning("benchmark unavailable for features: %s", e)
    ppy = calendars.sessions_per_year(insts[0].exchange)
    return frames, bench_close, ppy


def _artifact_path(model_id: int) -> Path:
    d = Path(get_settings().artifact_dir) / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"model_{model_id}.joblib"


def run_training(model_id: int, ctx: JobContext | None = None) -> None:
    with SessionLocal() as db:
        row = db.get(ModelRegistry, model_id)
        if row is None:
            return
        row.status = "running"
        db.commit()
        try:
            cfg = row.config
            insts = [md.get_instrument(db, i) for i in row.instrument_ids]
            if ctx:
                ctx.progress(0.05, "Loading market data")
            start, end = date.fromisoformat(cfg["start_date"]), date.fromisoformat(cfg["end_date"])
            frames, bench_close, ppy = _load_frames(db, insts, start, end)
            hp, seed = cfg["hyperparams"], int(cfg["seed"])
            seq_len = int(hp["seq_len"]) if row.model_type in SEQUENCE_MODELS else None
            ds, latest = build_dataset(frames, bench_close, row.target, row.horizon, ppy, seq_len)
            if ctx:
                ctx.progress(0.12, f"Dataset: {len(ds.y)} labelled rows; running walk-forward")
            result = evaluate(ds, row.model_type, row.target, row.horizon, hp, seed, int(cfg["n_folds"]), ctx.progress if ctx else None)
            if ctx:
                ctx.progress(0.85, "Fitting final model on all labelled data")
            task = task_for(row.target)
            X = ds.X_seq if seq_len else ds.X
            final = make_model(row.model_type, task, hp, seed)
            final.fit(X, ds.y)
            path = _artifact_path(row.id)
            joblib.dump({"model": final, "features": FEATURES, "task": task, "seq_len": seq_len, "ppy": ppy}, path)
            result["dataset"] = {
                "labelled_rows": int(len(ds.y)),
                "first_date": str(pd.Timestamp(ds.dates[0]).date()),
                "last_date": str(pd.Timestamp(ds.dates[-1]).date()),
                "instruments": len(frames),
                "benchmark_features": bench_close is not None,
                "periods_per_year": ppy,
            }
            builtin = final.importance(FEATURES) if hasattr(final, "importance") else []
            row.metrics = _clean(result)
            row.feature_importance = _clean(builtin or result.get("permutation_importance") or [])
            row.is_promoted = bool(result["promotion"]["promoted"])
            failed = [c["criterion"] for c in result["promotion"]["checks"] if not c["passed"]]
            row.promotion_reason = "All documented criteria passed" if row.is_promoted else "Not promoted — failed: " + "; ".join(failed)
            row.artifact_path = str(path)
            row.data_start, row.data_end = pd.Timestamp(ds.dates[0]).date(), pd.Timestamp(ds.dates[-1]).date()
            row.status, row.trained_at = "ready", datetime.now(UTC)
            db.commit()
        except Exception as e:
            db.rollback()
            row = db.get(ModelRegistry, model_id)
            assert row is not None
            row.status, row.error = "failed", getattr(e, "message", None) or str(e)
            db.commit()
            raise


def get_owned(db: Session, user_id: int, model_id: int) -> ModelRegistry:
    m = db.get(ModelRegistry, model_id)
    if m is None or m.user_id != user_id:
        raise NotFoundError(f"Model {model_id} not found")
    return m


def predict(db: Session, model: ModelRegistry, instrument: Instrument) -> ModelPrediction:
    if model.status != "ready" or not model.artifact_path:
        raise ValidationFailed("Model is not ready for inference")
    train_insts = [md.get_instrument(db, i) for i in model.instrument_ids]
    if instrument.country != train_insts[0].country:
        raise ValidationFailed("Instrument market differs from the model's training market")
    art = joblib.load(model.artifact_path)
    start = date.today() - timedelta(days=900)  # >= 400 sessions for warm-up + sequence windows
    frames, bench_close, ppy = _load_frames(db, [instrument], start, date.today())
    _, latest = build_dataset(frames, bench_close, model.target, model.horizon, ppy, art["seq_len"])
    if instrument.id not in latest:
        raise ValidationFailed("Not enough recent data to build features for this instrument")
    x, xs, asof = latest[instrument.id]
    X = xs[None, ...] if art["seq_len"] else x[None, :]
    raw = float(_predict(art["model"], X, art["task"])[0])
    rq = (model.metrics or {}).get("residual_quantiles") or {}
    pred = ModelPrediction(model_id=model.id, instrument_id=instrument.id, as_of_date=asof.date(), horizon=model.horizon, target=model.target)
    if model.target == "return":
        pred.predicted_return = float(np.expm1(raw))
        if rq:
            pred.interval_low, pred.interval_high = float(np.expm1(raw + rq["q05"])), float(np.expm1(raw + rq["q95"]))
            pred.interval_level = rq["level"]
    elif model.target == "direction":
        pred.probability_up = raw
    else:
        pred.predicted_volatility = max(raw, 0.0)
        if rq:
            pred.interval_low, pred.interval_high = max(raw + rq["q05"], 0.0), raw + rq["q95"]
            pred.interval_level = rq["level"]
    db.add(pred)
    db.commit()
    return pred


def resolve_outcomes(db: Session, model: ModelRegistry) -> int:
    """Join matured predictions to realized outcomes (simple return / annualized realized vol over the horizon)."""
    pending = list(db.execute(select(ModelPrediction).where(ModelPrediction.model_id == model.id, ModelPrediction.resolved_date.is_(None))).scalars())
    n = 0
    for p in pending:
        inst = db.get(Instrument, p.instrument_id)
        if inst is None:
            continue
        bars = md.load_bars(db, inst.id, p.as_of_date, None)
        if len(bars) <= p.horizon:
            continue
        c = bars["adj_close"]
        if bars.index[0].date() != p.as_of_date:
            continue
        p.actual_return = float(c.iloc[p.horizon] / c.iloc[0] - 1)
        lr = np.log(c / c.shift(1)).iloc[1 : p.horizon + 1]
        ppy = calendars.sessions_per_year(inst.exchange)
        p.actual_volatility = float(lr.std(ddof=1) * np.sqrt(ppy)) if p.horizon >= 2 else None
        p.resolved_date = bars.index[p.horizon].date()
        n += 1
    if n:
        db.commit()
    return n
