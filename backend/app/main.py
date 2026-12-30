"""FastAPI entrypoint for HomeGuard AI (Phase 5 Pro Edition)."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import db_session, init_db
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
    notifications,
    schedules,
    stream,
    system,
)
from app.services.ai_queue import get_ai_worker_pool
from app.services.escalation_service import escalation_worker
from app.services.ftp_server import FTPServerManager
from app.services.health_service import health_check_worker
from app.services.notification_service import ensure_vapid_keys
from app.services.retention_service import retention_worker
from app.services.scheduler_service import schedule_worker
from app.services.security_utils import validate_vapid_subject
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
# Prevent httpx from logging full Telegram Bot token URLs on every getUpdates poll
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("homeguard")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Manage startup and shutdown of DB, SSE, FTP/FTPS, Telegram, retention, health, scheduler & escalation."""
    settings.ensure_directories()
    init_db()
    with db_session() as _db:
        ensure_vapid_keys(_db)
    try:
        validate_vapid_subject(settings.vapid_subject)
    except ValueError as exc:
        logger.warning(
            "VAPID_SUBJECT chưa hợp lệ cho Apple APNs (%s). Hãy cấu hình https://... hoặc mailto:user@domain.com thật.",
            exc,
        )
    get_sse_hub().bind_loop(asyncio.get_running_loop())

    ftp_manager = FTPServerManager()
    ftp_manager.start()

    telegram_service = get_telegram_service()
    if settings.telegram_enabled:
        await telegram_service.start()
    else:
        logger.info("Telegram bot disabled (TELEGRAM_ENABLED=false); Notification Center & Web Push active.")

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
        get_ai_worker_pool().shutdown()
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

class SelectiveGZipMiddleware:
    """Apply GZip to normal responses while bypassing SSE `/api/stream/*` to prevent buffering."""

    def __init__(self, asgi_app, minimum_size: int = 1000) -> None:
        self.raw_app = asgi_app
        self.gzip_app = GZipMiddleware(asgi_app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope.get("path", "").startswith("/api/stream"):
            await self.raw_app(scope, receive, send)
            return
        await self.gzip_app(scope, receive, send)


app.add_middleware(SelectiveGZipMiddleware, minimum_size=1000)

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
async def add_security_and_perf_headers(request: Request, call_next):
    start_ts = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
    if elapsed_ms > 500.0 and not request.url.path.startswith("/api/stream"):
        logger.warning(
            "Slow endpoint %s %s took %.1fms",
            request.method,
            request.url.path,
            elapsed_ms,
        )

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = CSP_POLICY
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # Long-term immutable cache ONLY for hashed Vite assets (never media or JSON APIs)
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"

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
app.include_router(notifications.router)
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
        normalized = (full_path or "").lstrip("/")
        candidate = (frontend_dist / normalized).resolve()
        dist_root = frontend_dist.resolve()
        if normalized and candidate.is_relative_to(dist_root) and candidate.is_file():
            resp = FileResponse(candidate)
            if normalized in {"sw.js", "manifest.webmanifest"}:
                resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            if normalized == "sw.js":
                resp.headers["Service-Worker-Allowed"] = "/"
            return resp

        static_exts = (
            ".js", ".mjs", ".css", ".map", ".png", ".jpg", ".jpeg",
            ".webp", ".svg", ".ico", ".woff", ".woff2", ".json", ".webmanifest",
        )
        if (
            normalized.startswith(("assets/", "api/", "storage/"))
            or Path(normalized).suffix.lower() in static_exts
        ):
            raise HTTPException(status_code=404, detail="Not Found")

        resp = FileResponse(frontend_dist / "index.html")
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp
