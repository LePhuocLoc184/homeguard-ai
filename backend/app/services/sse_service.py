"""Lightweight Server-Sent Events (SSE) pub-sub hub for real-time dashboard updates."""

import asyncio
import json
import logging
from functools import lru_cache
from typing import Any, Dict, Optional, Set

logger = logging.getLogger(__name__)


class SSEHub:
    """Broadcasts JSON events to connected SSE dashboard clients."""

    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscribers: Set[asyncio.Queue] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event_type: str, data: Dict[str, Any]) -> None:
        if not self._subscribers:
            return
        payload = {"type": event_type, "data": data}
        dead: list[asyncio.Queue] = []
        for q in list(self._subscribers):
            try:
                if q.full():
                    q.get_nowait()
                q.put_nowait(payload)
            except Exception:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    def publish_threadsafe(self, event_type: str, data: Dict[str, Any]) -> None:
        """Safe to invoke from sync worker threads (e.g. FTP server or ingestion)."""
        if self._loop is None or self._loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.publish(event_type, data), self._loop)
        except Exception as exc:
            logger.debug("SSE publish failed: %s", exc)

    @staticmethod
    def format_sse(event_type: str, data: Dict[str, Any]) -> str:
        return f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"


@lru_cache
def get_sse_hub() -> SSEHub:
    return SSEHub()
