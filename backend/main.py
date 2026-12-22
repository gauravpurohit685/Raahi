"""FastAPI application entrypoint for Raahi Last-Mile Delivery Optimisation Platform."""

from __future__ import annotations

import os
import shutil
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from backend.routers.v1 import router as v1_router
from backend.demo_sessions import DemoSessions
from backend.services.engine import BASE_DIR, DEFAULT_DB_PATH, RaahiService


def create_app(db_path: Path | str | None = None) -> FastAPI:
    resolved_db = Path(db_path or os.environ.get("RAAHI_DB_PATH", str(DEFAULT_DB_PATH)))
    if not resolved_db.is_absolute():
        resolved_db = BASE_DIR / resolved_db

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        public_demo = os.getenv("RAAHI_PUBLIC_DEMO", "0") == "1"
        app.state.raahi_service = RaahiService(db_path=resolved_db)
        if public_demo:
            template_db = resolved_db.parent / "raahi_template.sqlite3"
            shutil.copyfile(resolved_db, template_db)
            app.state.demo_sessions = DemoSessions(template_db)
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

    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    origins.extend(origin.strip().rstrip("/") for origin in os.getenv("RAAHI_CORS_ORIGINS", "").split(",") if origin.strip())

    if os.getenv("RAAHI_PUBLIC_DEMO", "0") == "1":
        # One instance is used by the Render demo. These limits bound expensive public work.
        recent: deque[float] = deque()
        expensive = {"/api/v1/optimise", "/api/v1/replan", "/api/v1/demo/load", "/api/v1/demo/reset", "/api/v1/scenarios", "/api/v1/confirmations", "/api/v1/demo-mode/step"}

        @app.middleware("http")
        async def public_demo_limits(request: Request, call_next):
            path = request.url.path
            if path == "/api/v1/orders/upload" and request.method == "POST":
                return JSONResponse({"detail": "Uploads are disabled on the public synthetic demo."}, status_code=403)
            is_expensive = (
                path in expensive
                or path.endswith("/settings")
                or path.startswith("/api/v1/disruptions/")
                or (path.startswith("/api/v1/customer/track/") and path.endswith("/action"))
            )
            if request.method in {"POST", "PATCH"} and is_expensive:
                now = time.monotonic()
                while recent and recent[0] <= now - 60:
                    recent.popleft()
                if len(recent) >= 12:
                    return JSONResponse({"detail": "Demo calculation limit reached; retry in a minute."}, status_code=429)
                recent.append(now)
            return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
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
