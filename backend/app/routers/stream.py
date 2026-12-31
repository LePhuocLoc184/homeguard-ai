"""Phase 4 Real-time Server-Sent Events (SSE) stream."""

import asyncio

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from app.database import db_session
from app.services.auth_service import resolve_user_and_session
from app.services.sse_service import get_sse_hub

router = APIRouter(prefix="/api/stream", tags=["stream"])


@router.get("/events")
async def stream_events(request: Request):
    """Push real-time event, camera, and house-mode updates to the dashboard.

    Authenticates using a short-lived DB session so the long-lived SSE stream
    never pins a PostgreSQL connection idle in transaction.
    """
    with db_session() as db:
        user, _sess = resolve_user_and_session(request, db)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Vui lòng đăng nhập để tiếp tục.",
            )

    hub = get_sse_hub()
    queue = hub.subscribe()

    async def event_generator():
        try:
            yield ": stream-open\n\n"
            yield hub.format_sse("connected", {"status": "ok"})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield hub.format_sse(msg["type"], msg["data"])
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            hub.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
