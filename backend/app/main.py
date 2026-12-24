"""FastAPI entrypoint for HomeGuard AI (Phase 5 Pro Edition)."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import init_db
from app.routers import (
    admin,
    analytics,
    assistant,
    auth,
    cameras,
    events,
    faces,
    hooks,
    ingest,
    media,
    schedules,
    stream,
    system,
)
from app.services.escalation_service import escalation_worker
from app.services.ftp_server import FTPServerManager
from app.services.health_service import health_check_worker
from app.services.retention_service import retention_worker
from app.services.scheduler_service import schedule_worker
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("homeguard")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Manage startup and shutdown of DB, SSE, FTP/FTPS, Telegram, retention, health, scheduler & escalation."""
    settings.ensure_directories()
    init_db()
    get_sse_hub().bind_loop(asyncio.get_running_loop())

    ftp_manager = FTPServerManager()
    ftp_manager.start()

    telegram_service = get_telegram_service()
    await telegram_service.start()

    stop_event = asyncio.Event()
    bg_tasks = [
        asyncio.create_task(retention_worker(stop_event)),
        asyncio.create_task(health_check_worker(stop_event)),
        asyncio.create_task(schedule_worker(stop_event)),
        asyncio.create_task(escalation_worker(stop_event)),
    ]

    logger.info(
        "%s v5.0 (%s) started on %s:%d",
        settings.app_name,
        settings.app_env,
        settings.app_host,
        settings.app_port,
    )
    try:
        yield
    finally:
        stop_event.set()
        for task in bg_tasks:
            task.cancel()
        await asyncio.gather(*bg_tasks, return_exceptions=True)
        await telegram_service.stop()
        ftp_manager.stop()
        logger.info("%s shut down cleanly.", settings.app_name)


docs_kwargs = (
    {"docs_url": None, "redoc_url": None, "openapi_url": None}
    if settings.is_production
    else {}
)

app = FastAPI(
    title=settings.app_name,
    version="5.0.0",
    description="Pro Edition Event-driven Cloud AI home surveillance.",
    lifespan=lifespan,
    **docs_kwargs,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' blob: data:; "
    "connect-src 'self'; "
    "media-src 'self' blob:; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'self'"
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = CSP_POLICY
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(auth.router)
app.include_router(hooks.router)
app.include_router(system.router)
app.include_router(cameras.router)
app.include_router(events.router)
app.include_router(ingest.router)
app.include_router(faces.router)
app.include_router(schedules.router)
app.include_router(assistant.router)
app.include_router(analytics.router)
app.include_router(admin.router)
app.include_router(stream.router)
app.include_router(media.router)


@app.get("/health", tags=["system"])
@app.get("/api/health", tags=["system"])
def health_check() -> dict:
    return {"status": "ok", "app": settings.app_name, "version": "5.0.0"}


# Serve built React frontend when available
frontend_dist = Path(settings.frontend_dist_dir)
if frontend_dist.exists() and (frontend_dist / "index.html").exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        candidate = frontend_dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(frontend_dist / "index.html")
