"""QuantEdge FastAPI application (modular monolith)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.middleware import RequestIdMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.WARNING)


def _include_routers(api: APIRouter) -> None:
    from app.api.v1 import auth, health, markets, research

    api.include_router(health.router)
    api.include_router(auth.router)
    api.include_router(markets.router)
    api.include_router(research.router)
    try:
        from app.api.v1 import analytics, forecasting, paper
    except ImportError:  # modules are added incrementally
        return
    api.include_router(forecasting.router)
    api.include_router(analytics.router)
    api.include_router(paper.router)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.db.session import SessionLocal
    from app.jobs.runner import fail_interrupted_jobs
    from app.market_data.instrument_seed import seed_instruments

    with SessionLocal() as db:
        n = seed_instruments(db)
        if n:
            logging.getLogger("quantedge").info("seeded %d instruments (metadata only)", n)
        interrupted = fail_interrupted_jobs(db)
        if interrupted:
            logging.getLogger("quantedge").warning("marked %d interrupted jobs as failed", interrupted)
    yield


def create_app(*, run_lifespan: bool = True) -> FastAPI:
    s = get_settings()
    s.assert_safe_for_production()
    app = FastAPI(
        title=s.app_name,
        version="0.1.0",
        description="Quantitative research, backtesting, risk analytics and simulated (paper) trading. Educational use only.",
        lifespan=lifespan if run_lifespan else None,
        docs_url=f"{s.api_prefix}/docs",
        openapi_url=f"{s.api_prefix}/openapi.json",
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    install_error_handlers(app)
    api = APIRouter(prefix=s.api_prefix)
    _include_routers(api)
    app.include_router(api)
    return app


app = create_app()
