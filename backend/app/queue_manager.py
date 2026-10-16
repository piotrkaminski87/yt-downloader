"""Queue Concurrency Limiter, Pause/Resume Controller, and Post-Queue Power Manager.

Replaces unbounded parallel downloads with bounded concurrency (default: 2, range: 1 to 5),
enforcing queue ordering via threading and asyncio semaphores.
Provides pause/resume task lifecycle management and post-completion power execution.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Dict, Optional, Sequence
from pathlib import Path

from backend.app.power import PowerAction, execute_power_action

logger = logging.getLogger("yt_downloader.queue")

DEFAULT_CONCURRENCY = 2
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 5


class QueueManager:
    """Manages download concurrency limits, queue state transitions, and post-queue actions."""

    def __init__(self, max_concurrent: int = DEFAULT_CONCURRENCY) -> None:
        self._max_concurrent = max(MIN_CONCURRENCY, min(MAX_CONCURRENCY, max_concurrent))
        self._concurrency_semaphore = threading.Semaphore(self._max_concurrent)
        self._async_semaphore: Optional[asyncio.Semaphore] = None
        self._post_queue_action: str = "none"
        self._post_queue_executed: bool = False
        self._queue_lock = threading.RLock()

    @property
    def max_concurrent(self) -> int:
        """Return the active concurrency download limit."""
        with self._queue_lock:
            return self._max_concurrent

    def get_max_concurrent(self) -> int:
        """Fetch current maximum concurrent downloads."""
        return self.max_concurrent

    def get_max_concurrent_downloads(self) -> int:
        """Alias for get_max_concurrent."""
        return self.max_concurrent

    def set_max_concurrent(self, limit: int) -> int:
        """Dynamically adjust concurrency limit (clamped between 1 and 5) and adapt semaphore."""
        clean_limit = max(MIN_CONCURRENCY, min(MAX_CONCURRENCY, int(limit)))
        with self._queue_lock:
            diff = clean_limit - self._max_concurrent
            self._max_concurrent = clean_limit
            if diff > 0:
                for _ in range(diff):
                    self._concurrency_semaphore.release()
            elif diff < 0:
                for _ in range(abs(diff)):
                    self._concurrency_semaphore.acquire(blocking=False)

        logger.info("Updated queue concurrency limit to %d (active permits adjusted)", clean_limit)
        return clean_limit

    def set_max_concurrent_downloads(self, limit: int) -> int:
        """Alias for set_max_concurrent."""
        return self.set_max_concurrent(limit)

    def get_async_semaphore(self) -> asyncio.Semaphore:
        """Fetch or initialize asyncio.Semaphore matching current concurrency limit."""
        if self._async_semaphore is None:
            self._async_semaphore = asyncio.Semaphore(self._max_concurrent)
        return self._async_semaphore

    def get_post_queue_action(self) -> str:
        """Fetch active post-queue action setting."""
        with self._queue_lock:
            return self._post_queue_action

    def set_post_queue_action(self, action: str) -> str:
        """Set post-queue action (none, quit, sleep, shutdown)."""
        act_clean = str(action).lower().strip()
        valid = {PowerAction.NONE.value, PowerAction.QUIT.value, PowerAction.SLEEP.value, PowerAction.SHUTDOWN.value}
        if act_clean not in valid:
            act_clean = "none"
        with self._queue_lock:
            self._post_queue_action = act_clean
            self._post_queue_executed = False
        logger.info("Configured post-queue power action: %s", act_clean)
        return act_clean

    def check_and_trigger_post_queue(self, total_files: int, active_files: int, queued_files: int, completed_files: int, failed_files: int) -> bool:
        """Check if all tasks in queue reached completed state and trigger power action if configured."""
        with self._queue_lock:
            action = self._post_queue_action
            if action in {"none", "", "null"}:
                return False

            if total_files > 0 and active_files == 0 and queued_files == 0:
                if completed_files > 0 and failed_files == 0 and not self._post_queue_executed:
                    self._post_queue_executed = True
                    logger.info("All %d tasks completed cleanly. Triggering post-queue action: %s", completed_files, action)
                    execute_power_action(action)
                    return True
        return False


class _QueueManagerProxy:
    """Dynamic proxy delegating to singleton task_manager in downloader."""
    def __getattr__(self, name: str) -> Any:
        from backend.app.downloader import task_manager
        return getattr(task_manager, name)


queue_manager = _QueueManagerProxy()

