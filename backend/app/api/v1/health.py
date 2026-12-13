from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import select, text

from app.api.deps import DB
from app.market_data.providers import all_providers
from app.models import ProviderHealth

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health(db: DB) -> dict:
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unreachable", "time": datetime.now(UTC).isoformat()}


@router.get("/data-providers")
def provider_health(db: DB) -> list[dict]:
    rows = {h.provider: h for h in db.execute(select(ProviderHealth)).scalars()}
    out = []
    for name, p in all_providers().items():
        h = rows.get(name)
        out.append(
            {
                "provider": name,
                "enabled": p.enabled,
                "status": "disabled" if not p.enabled else (h.status if h else "unknown"),
                "adjustment_policy": p.adjustment_policy,
                "last_success_at": h.last_success_at.isoformat() if h and h.last_success_at else None,
                "last_error_at": h.last_error_at.isoformat() if h and h.last_error_at else None,
                "last_error": h.last_error if h else None,
                "consecutive_failures": h.consecutive_failures if h else 0,
                "notes": (
                    "Unofficial Yahoo Finance data via yfinance: delayed, rate-limited, research use; BSE coverage incomplete."
                    if name == "yfinance"
                    else "Requires ALPHA_VANTAGE_API_KEY; free tier is unadjusted and rate-limited."
                ),
            }
        )
    return out
