from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow


class ModelRegistry(Base):
    __tablename__ = "model_registry"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("job_runs.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(160))
    model_type: Mapped[str] = mapped_column(String(32))  # baseline_mean|random_forest|xgboost|lstm|tcn
    version: Mapped[int] = mapped_column(Integer, default=1)
    target: Mapped[str] = mapped_column(String(24))  # return | direction | volatility
    horizon: Mapped[int] = mapped_column(Integer)  # sessions
    feature_version: Mapped[str] = mapped_column(String(16))
    instrument_ids: Mapped[list] = mapped_column(JSON)
    config: Mapped[dict] = mapped_column(JSON)  # hyper-params, seed, split config
    status: Mapped[str] = mapped_column(String(16), default="queued")
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    feature_importance: Mapped[list | None] = mapped_column(JSON, nullable=True)
    is_promoted: Mapped[bool] = mapped_column(Boolean, default=False)
    promotion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(String(400), nullable=True)  # never exposed via API
    data_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    trained_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ModelPrediction(Base):
    __tablename__ = "model_predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("model_registry.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    as_of_date: Mapped[date] = mapped_column(Date)  # last session whose data was used
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    horizon: Mapped[int] = mapped_column(Integer)
    target: Mapped[str] = mapped_column(String(24))
    predicted_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_volatility: Mapped[float | None] = mapped_column(Float, nullable=True)
    probability_up: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_volatility: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
