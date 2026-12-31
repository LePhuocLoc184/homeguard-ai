"""Bounded async-safe worker queue for heavy CPU AI / OpenCV tasks (Phase 6)."""

import asyncio
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable, Dict, TypeVar

from app.config import get_settings

logger = logging.getLogger(__name__)
T = TypeVar("T")


class AIQueueFullError(RuntimeError):
    """Raised when incoming AI snapshot queue reaches AI_QUEUE_MAX_SIZE."""


class BoundedAIWorkerPool:
    """Limits concurrent CPU AI jobs to prevent OOM & keep FastAPI event loop responsive."""

    def __init__(self) -> None:
        settings = get_settings()
        self._max_workers = max(1, settings.ai_worker_threads)
        self._max_queue = max(2, settings.ai_queue_max_size)
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="hg-ai",
        )
        self._lock = threading.Lock()
        self._pending = 0
        self._active = 0

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {
                "active": self._active,
                "queued": max(0, self._pending - self._active),
                "pending": self._pending,
                "max_size": self._max_queue,
                "workers": self._max_workers,
            }

    async def run(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        with self._lock:
            if self._pending >= self._max_queue:
                raise AIQueueFullError(
                    f"AI queue saturated ({self._pending}/{self._max_queue}). Retry shortly."
                )
            self._pending += 1

        started = False

        def _wrapped() -> T:
            nonlocal started
            with self._lock:
                started = True
                self._active += 1
            try:
                return fn(*args, **kwargs)
            finally:
                with self._lock:
                    self._active = max(0, self._active - 1)
                    self._pending = max(0, self._pending - 1)

        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(self._executor, partial(_wrapped))
        except BaseException:
            # Release reserved queue slot if task was cancelled or rejected before _wrapped started
            with self._lock:
                if not started:
                    self._pending = max(0, self._pending - 1)
            raise

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


_POOL: BoundedAIWorkerPool | None = None
_POOL_LOCK = threading.Lock()


def get_ai_worker_pool() -> BoundedAIWorkerPool:
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                _POOL = BoundedAIWorkerPool()
    return _POOL


async def run_ai_task(fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    return await get_ai_worker_pool().run(fn, *args, **kwargs)
