"""Phase 4 Real-time Server-Sent Events (SSE) stream."""

import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.models import User
from app.services.auth_service import require_auth
from app.services.sse_service import get_sse_hub

router = APIRouter(prefix="/api/stream", tags=["stream"])


@router.get("/events")
async def stream_events(
    request: Request,
    _user: User = Depends(require_auth),
):
    """Push real-time event, camera, and house-mode updates to the dashboard."""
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
