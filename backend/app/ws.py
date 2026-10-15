"""WebSocket Connection Manager and Real-Time Event Dispatcher.

Handles:
- Active WebSocket subscriber management
- Thread-safe event dispatch from worker threads (ThreadPoolExecutor) to the asyncio event loop
- Per-task progress broadcasting to connected frontend clients
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional, Set

from fastapi import WebSocket

from backend.app.schemas import WebSocketProgressMessage

logger = logging.getLogger("yt_downloader.ws")


class ConnectionManager:
    """Thread-safe WebSocket broadcast manager for download progress streaming."""

    def __init__(self) -> None:
        self._active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Register the running asyncio event loop for thread-safe cross-thread scheduling."""
        self._loop = loop

    @property
    def loop(self) -> Optional[asyncio.AbstractEventLoop]:
        """Current registered event loop."""
        return self._loop

    async def connect(self, websocket: WebSocket) -> bool:
        """Register a newly accepted WebSocket connection after validating origin."""
        origin = websocket.headers.get("origin")
        if origin and origin != "null" and not origin.startswith("file://"):
            try:
                import urllib.parse

                parsed = urllib.parse.urlsplit(origin)
                if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
                    logger.warning("Rejected WebSocket client from unauthorized origin: %s", origin)
                    await websocket.close(code=1008, reason="Forbidden: Invalid origin")
                    return False
            except Exception:
                await websocket.close(code=1008, reason="Forbidden: Invalid origin")
                return False

        await websocket.accept()
        async with self._lock:
            self._active_connections.add(websocket)
        logger.info(
            "WebSocket client connected. Total active subscribers: %d",
            len(self._active_connections),
        )
        return True

    async def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a disconnected WebSocket connection."""
        async with self._lock:
            self._active_connections.discard(websocket)
        logger.info(
            "WebSocket client disconnected. Total active subscribers: %d",
            len(self._active_connections),
        )

    async def broadcast(self, message: Dict[str, Any]) -> None:
        """Asynchronously send JSON payload to all active WebSocket clients."""
        async with self._lock:
            connections = list(self._active_connections)

        if not connections:
            return

        dead_connections = []
        for connection in connections:
            try:
                await connection.send_json(message)
            except Exception as err:
                logger.debug("Failed sending update to client (%s), removing socket", err)
                dead_connections.append(connection)

        if dead_connections:
            async with self._lock:
                for dead in dead_connections:
                    self._active_connections.discard(dead)

    def broadcast_sync(self, message: Dict[str, Any]) -> None:
        """Thread-safe synchronous bridge: Dispatch an event from a worker thread to asyncio loop."""
        if self._loop is None or self._loop.is_closed():
            logger.debug("Asyncio loop not available; skipping broadcast")
            return

        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(message), self._loop)
        except Exception as err:
            logger.error("Failed to schedule broadcast from worker thread: %s", err)


# Global singleton manager instance
ws_manager = ConnectionManager()

