"""FastAPI application entry point."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import ai, auth, organizations, reports, work
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_db, get_sessionmaker
from app.services.reminders import ReminderScheduler

logger = logging.getLogger("app")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    interval = get_settings().reminder_interval_seconds
    scheduler = ReminderScheduler(get_sessionmaker(), interval) if interval else None
    if scheduler:
        scheduler.start()
    yield
    if scheduler:
        scheduler.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="TaskFlow",
        version="0.1.0",
        description="Portfolio project: multi-tenant project and task management with a bounded "
        "AI planner. Demo data is fictional.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "unhandled error", extra={"request_id": request_id, "path": request.url.path}
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "request_id": request_id},
            )
        if not request.url.path.startswith(DOCS_PATHS):
            for k, v in SECURITY_HEADERS.items():
                response.headers.setdefault(k, v)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )
        return response

    @app.get("/health", tags=["ops"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["ops"], response_model=None)
    def ready(db: Session = Depends(get_db)) -> dict[str, str] | JSONResponse:
        try:
            db.execute(text("SELECT 1 FROM alembic_version"))
        except Exception:
            logger.exception("readiness check failed")
            return JSONResponse(
                status_code=503, content={"status": "unavailable", "database": "unavailable"}
            )
        return {
            "status": "ready",
            "database": "ok",
            "ai": settings.ai_provider if settings.ai_enabled else "disabled",
            "email": "smtp" if settings.email_enabled else "outbox",
        }

    for router in (auth.router, organizations.router, work.router, reports.router, ai.router):
        app.include_router(router)
    return app


app = create_app()
