"""Strategy persistence with immutable versions."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.models import Strategy, StrategyVersion
from app.services.audit import audit
from app.strategies.definitions import CATALOG, validate_params

SIZING_METHODS = {"equal_weight", "fixed_fraction"}


def normalize_config(strategy_type: str, config: dict[str, Any]) -> dict[str, Any]:
    params = validate_params(strategy_type, config.get("params"))
    sizing = config.get("sizing_method", "equal_weight")
    if sizing not in SIZING_METHODS:
        raise ValidationFailed(f"sizing_method must be one of {sorted(SIZING_METHODS)}")
    errors = []

    def frac(name: str, default: float | None, lo: float, hi: float) -> float | None:
        v = config.get(name, default)
        if v is None:
            return None
        try:
            v = float(v)
        except (TypeError, ValueError):
            errors.append(f"{name} must be a number")
            return None
        if not lo <= v <= hi:
            errors.append(f"{name} must be between {lo} and {hi}")
        return v

    out = {
        "params": params,
        "sizing_method": sizing,
        "position_fraction": frac("position_fraction", 1.0, 0.01, 1.0),
        "max_exposure": frac("max_exposure", 1.0, 0.01, 1.0),
        "stop_loss_pct": frac("stop_loss_pct", None, 0.005, 0.9),
        "take_profit_pct": frac("take_profit_pct", None, 0.005, 10.0),
        "rebalance": "on_signal",
    }
    if config.get("rebalance", "on_signal") != "on_signal":
        errors.append("only rebalance='on_signal' is supported (positions change only when signals change)")
    if errors:
        raise ValidationFailed("Invalid strategy configuration", details=errors)
    return out


def get_owned(db: Session, user_id: int, strategy_id: int) -> Strategy:
    s = db.get(Strategy, strategy_id)
    if s is None or s.user_id != user_id:
        raise NotFoundError(f"Strategy {strategy_id} not found")
    return s


def current_version(db: Session, s: Strategy) -> StrategyVersion:
    v = db.execute(
        select(StrategyVersion).where(StrategyVersion.strategy_id == s.id, StrategyVersion.version == s.version)
    ).scalar_one()
    return v


def create(db: Session, user_id: int, name: str, strategy_type: str, config: dict, description: str | None) -> Strategy:
    if strategy_type not in CATALOG:
        raise ValidationFailed(f"Unknown strategy type {strategy_type!r}", details={"allowed": sorted(CATALOG)})
    cfg = normalize_config(strategy_type, config)
    s = Strategy(user_id=user_id, name=name.strip(), strategy_type=strategy_type, config=cfg, version=1, description=description)
    db.add(s)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError(f"A strategy named {name!r} already exists") from e
    db.add(StrategyVersion(strategy_id=s.id, version=1, strategy_type=strategy_type, config=cfg))
    audit(db, user_id, "strategy.create", "strategy", s.id, version=1)
    db.commit()
    return s


def update(db: Session, user_id: int, strategy_id: int, name: str | None, config: dict | None, description: str | None) -> Strategy:
    s = get_owned(db, user_id, strategy_id)
    if name is not None:
        s.name = name.strip()
    if description is not None:
        s.description = description
    if config is not None:
        cfg = normalize_config(s.strategy_type, config)
        if cfg != s.config:
            s.version += 1
            s.config = cfg
            db.add(StrategyVersion(strategy_id=s.id, version=s.version, strategy_type=s.strategy_type, config=cfg))
            audit(db, user_id, "strategy.new_version", "strategy", s.id, version=s.version)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("A strategy with that name already exists") from e
    return s


def clone(db: Session, user_id: int, strategy_id: int) -> Strategy:
    s = get_owned(db, user_id, strategy_id)
    base = f"{s.name} (copy)"
    name, k = base, 2
    existing = set(db.execute(select(Strategy.name).where(Strategy.user_id == user_id)).scalars())
    while name in existing:
        name, k = f"{base} {k}", k + 1
    return create(db, user_id, name, s.strategy_type, s.config, s.description)


def versions(db: Session, user_id: int, strategy_id: int) -> list[StrategyVersion]:
    get_owned(db, user_id, strategy_id)
    return list(
        db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id).order_by(StrategyVersion.version.desc())).scalars()
    )
