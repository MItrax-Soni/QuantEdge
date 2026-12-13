from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, Paging
from app.core.errors import ConflictError
from app.core.middleware import expensive_limit
from app.features.builder import FEATURE_VERSION, FEATURES
from app.forecasting import service as fc
from app.forecasting.models import DEFAULT_HYPERPARAMS, MODEL_TYPES
from app.market_data import service as md
from app.models import ModelPrediction, ModelRegistry
from app.schemas.common import Accepted

router = APIRouter(prefix="/models", tags=["models"])

DISCLAIMER = (
    "Model outputs are uncertain research estimates derived from historical patterns. They are not trade "
    "instructions, not guaranteed returns and not personalized investment advice."
)


class TrainIn(BaseModel):
    model_type: Literal["baseline_mean", "random_forest", "xgboost", "lstm", "tcn"]
    target: Literal["return", "direction", "volatility"] = "return"
    horizon: Literal[1, 5, 20] = 5
    instrument_ids: list[int] = Field(min_length=1, max_length=10)
    start_date: date | None = None
    end_date: date | None = None
    seed: int = Field(42, ge=0, le=2**31 - 1)
    n_folds: int = Field(5, ge=3, le=8)
    hyperparams: dict[str, float | int] | None = None
    name: str | None = Field(None, max_length=160)


class PredictIn(BaseModel):
    instrument_id: int


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    model_type: str
    version: int
    target: str
    horizon: int
    feature_version: str
    instrument_ids: list
    config: dict
    status: str
    is_promoted: bool
    promotion_reason: str | None
    data_start: date | None
    data_end: date | None
    error: str | None
    job_id: int | None
    created_at: datetime
    trained_at: datetime | None


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    model_id: int
    instrument_id: int
    as_of_date: date
    created_at: datetime
    horizon: int
    target: str
    predicted_return: float | None
    predicted_volatility: float | None
    probability_up: float | None
    interval_low: float | None
    interval_high: float | None
    interval_level: float | None
    actual_return: float | None
    actual_volatility: float | None
    resolved_date: date | None


@router.get("/catalog")
def model_catalog(user: CurrentUser) -> dict:
    return {
        "model_types": MODEL_TYPES,
        "default_hyperparams": DEFAULT_HYPERPARAMS,
        "targets": {
            "return": "Forward log return over the horizon (reported as simple return)",
            "direction": "Probability the forward return is positive",
            "volatility": "Annualized realized volatility over the horizon (horizon >= 5)",
        },
        "horizons": [1, 5, 20],
        "feature_version": FEATURE_VERSION,
        "features": FEATURES,
        "disclaimer": DISCLAIMER,
    }


@router.post("/train", response_model=Accepted, status_code=202, dependencies=[Depends(expensive_limit)])
def train(body: TrainIn, user: CurrentUser, db: DB) -> Accepted:
    row = fc.create_training(db, user.id, body.model_dump())
    return Accepted(job_id=row.job_id or 0, entity_id=row.id, status=row.status)


@router.get("", response_model=list[ModelOut])
def list_models(user: CurrentUser, db: DB, page: Paging) -> list[ModelRegistry]:
    return list(
        db.execute(
            select(ModelRegistry).where(ModelRegistry.user_id == user.id).order_by(ModelRegistry.created_at.desc()).limit(page.limit).offset(page.offset)
        ).scalars()
    )


@router.get("/{model_id}", response_model=ModelOut)
def get_model(model_id: int, user: CurrentUser, db: DB) -> ModelRegistry:
    return fc.get_owned(db, user.id, model_id)


@router.get("/{model_id}/metrics")
def model_metrics(model_id: int, user: CurrentUser, db: DB) -> dict:
    m = fc.get_owned(db, user.id, model_id)
    return {"model_id": m.id, "status": m.status, "metrics": m.metrics, "feature_importance": m.feature_importance,
            "is_promoted": m.is_promoted, "promotion_reason": m.promotion_reason, "disclaimer": DISCLAIMER}


@router.post("/{model_id}/predict", response_model=PredictionOut, dependencies=[Depends(expensive_limit)])
def model_predict(model_id: int, body: PredictIn, user: CurrentUser, db: DB) -> ModelPrediction:
    m = fc.get_owned(db, user.id, model_id)
    inst = md.get_instrument(db, body.instrument_id)
    return fc.predict(db, m, inst)


@router.get("/{model_id}/predictions", response_model=list[PredictionOut])
def model_predictions(model_id: int, user: CurrentUser, db: DB, page: Paging) -> list[ModelPrediction]:
    m = fc.get_owned(db, user.id, model_id)
    fc.resolve_outcomes(db, m)
    return list(
        db.execute(
            select(ModelPrediction).where(ModelPrediction.model_id == m.id).order_by(ModelPrediction.created_at.desc()).limit(page.limit).offset(page.offset)
        ).scalars()
    )


@router.delete("/{model_id}", status_code=204)
def delete_model(model_id: int, user: CurrentUser, db: DB) -> Response:
    m = fc.get_owned(db, user.id, model_id)
    if m.status in {"queued", "running"}:
        raise ConflictError("Cannot delete a model while training is in progress")
    from pathlib import Path

    if m.artifact_path:
        Path(m.artifact_path).unlink(missing_ok=True)
    db.delete(m)
    db.commit()
    return Response(status_code=204)
