"""FastAPI application entrypoint for Raahi Last-Mile Delivery Optimisation Platform."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routers.v1 import router as v1_router
from backend.services.engine import DEFAULT_DB_PATH, RaahiService


def create_app(db_path: Path | str | None = None) -> FastAPI:
    resolved_db = Path(db_path or os.environ.get("RAAHI_DB_PATH", str(DEFAULT_DB_PATH)))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.raahi_service = RaahiService(db_path=resolved_db)
        yield

    app = FastAPI(
        title="Raahi Last-Mile Optimisation API",
        version="1.0.0",
        description=(
            "Versioned REST API wrapping Raahi's vehicle routing (PyVRP), "
            "shared-entrance consolidation, OSRM road-network matrix/geometry, "
            "ML first-attempt failure risk, and auditable rupee cost ledger."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(v1_router)

    @app.get("/")
    def root() -> dict[str, str]:
        return {"service": "raahi-backend", "docs": "/docs", "api": "/api/v1/health"}

    return app


app = create_app()
