"""Secure FastAPI Server Engine with Loopback Binding & Token Enforcement.

Standards:
- OWASP ASVS v4.0.3 V1 & V13: Session / Handshake Authentication & Anti-CSRF/SSRF
- OWASP ASVS v4.0.3 V14: Network Exposure Limitation (Loopback only)
- Defense-in-Depth: Security Headers (CSP, HSTS/Frame/Content-Type) & Strict CORS
"""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
import time
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, Optional, Sequence

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app.config import Settings, settings
from backend.app.downloader import task_manager
from backend.app.schemas import (
    CreateDownloadTaskRequest,
    TaskCancelResponse,
    TaskListResponse,
    TaskProgress,
)
from backend.app.security import (
    PathTraversalError,
    SecurityError,
    generate_session_token,
    validate_download_directory,
    verify_app_token,
)
from backend.app.ws import ws_manager

logger = logging.getLogger("yt_downloader.server")


# ==============================================================================
# Loopback Network Validation
# ==============================================================================

def validate_loopback_host(host: str) -> str:
    """Ensure host binding is strictly confined to the loopback interface (ASVS V14).

    Args:
        host: Target IP or hostname to bind.

    Returns:
        The validated loopback host.

    Raises:
        SecurityError: If host is not a loopback address.
    """
    cleaned = host.strip().lower()
    allowed_loopback = {"127.0.0.1", "localhost", "::1"}
    if cleaned not in allowed_loopback:
        raise SecurityError(
            f"Prohibited host binding '{host}'. The server must bind strictly to the loopback interface."
        )
    return host


def find_free_loopback_port(host: str = "127.0.0.1") -> int:
    """Dynamically allocate an available ephemeral TCP port on the loopback interface.

    Args:
        host: Loopback IP address (default 127.0.0.1).

    Returns:
        Allocated port integer.
    """
    valid_host = validate_loopback_host(host)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((valid_host, 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port = int(s.getsockname()[1])
        return port


# ==============================================================================
# Security Middleware (ASGI-Level)
# ==============================================================================

class SecurityHeadersMiddleware:
    """Injects robust HTTP security headers into every response (ASVS V14)."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                security_headers = [
                    (
                        b"content-security-policy",
                        b"default-src 'self'; "
                        b"script-src 'self'; "
                        b"style-src 'self' 'unsafe-inline'; "
                        b"img-src 'self' data: https:; "
                        b"connect-src 'self' ws://127.0.0.1:* http://127.0.0.1:*; "
                        b"font-src 'self' data:; "
                        b"object-src 'none'; "
                        b"frame-ancestors 'none'; "
                        b"base-uri 'self'; "
                        b"form-action 'self'",
                    ),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                    (b"cross-origin-resource-policy", b"same-origin"),
                ]
                headers.extend(security_headers)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


class AppTokenAuthMiddleware:
    """Enforces cryptographic per-session token on all REST requests and WebSocket handshakes.

    Mitigates:
    - Drive-by CSRF / SSRF attacks originating from malicious web pages visiting localhost.
    - Cross-Site WebSocket Hijacking (CSWSH) (ASVS V13).
    """

    def __init__(self, app: ASGIApp, session_token: str):
        self.app = app
        self.session_token = session_token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            # Allow CORS preflight requests to pass through to CORSMiddleware
            if scope.get("method") == "OPTIONS":
                await self.app(scope, receive, send)
                return

            headers = dict(scope.get("headers", []))
            provided_token = headers.get(b"x-app-token", b"").decode("latin-1")

            if not verify_app_token(provided_token, self.session_token):
                logger.warning("Rejected unauthorized HTTP request without valid X-App-Token header")
                response = JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Forbidden: Invalid or missing X-App-Token header."},
                )
                await response(scope, receive, send)
                return

            await self.app(scope, receive, send)
            return

        elif scope["type"] == "websocket":
            headers = dict(scope.get("headers", []))
            token = headers.get(b"x-app-token", b"").decode("latin-1")

            # Fallback to query param (?token=... or ?x-app-token=...) for standard browser WebSocket API
            if not token:
                raw_query = scope.get("query_string", b"").decode("latin-1")
                query_params = dict(urllib.parse.parse_qsl(raw_query))
                token = query_params.get("token") or query_params.get("x-app-token", "")

            if not verify_app_token(token, self.session_token):
                logger.warning("Rejected unauthorized WebSocket handshake without valid session token")
                # Reject WebSocket handshake before establishing connection
                message = await receive()
                if message["type"] == "websocket.connect":
                    await send({
                        "type": "websocket.close",
                        "code": 1008,  # Policy Violation
                        "reason": "Forbidden: Invalid or missing session token",
                    })
                return

            await self.app(scope, receive, send)
            return

        await self.app(scope, receive, send)


# ==============================================================================
# Request/Response Schemas
# ==============================================================================

class HealthResponse(BaseModel):
    """Health check status response."""
    status: str = "ok"
    app: str
    version: str
    timestamp: float


class SystemInfoResponse(BaseModel):
    """System runtime and binding information."""
    app_name: str
    version: str
    python_version: str
    platform: str
    host: str
    port: int


class DirectoryValidationRequest(BaseModel):
    """Payload for path traversal validation."""
    path: str = Field(..., description="Filesystem directory path to validate")


class DirectoryValidationResponse(BaseModel):
    """Result of path traversal validation."""
    valid: bool
    resolved_path: str


# ==============================================================================
# Application Factory
# ==============================================================================

def create_app(
    session_token: str,
    app_settings: Optional[Settings] = None,
    allowed_download_roots: Optional[Sequence[Path | str]] = None,
) -> FastAPI:
    """Create and configure the hardened FastAPI desktop backend instance.

    Args:
        session_token: Active per-session token for authentication.
        app_settings: Optional application settings override.
        allowed_download_roots: Optional custom allowlisted download roots.

    Returns:
        Configured FastAPI application instance.
    """
    cfg = app_settings or settings
    if allowed_download_roots is not None:
        task_manager.set_allowed_roots(allowed_download_roots)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # Register the running asyncio event loop with ws_manager for thread-safe cross-thread dispatch
        loop = asyncio.get_running_loop()
        ws_manager.set_event_loop(loop)
        logger.info(
            "FastAPI secure desktop backend started (Loopback: %s, Port: %d)",
            cfg.HOST,
            cfg.PORT,
        )
        yield
        task_manager.shutdown()
        logger.info("FastAPI secure desktop backend stopped")

    app = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        docs_url=None,  # Disabled in production desktop builds to prevent API discovery
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    # 1. Attach Security Headers Middleware (Outer Layer)
    app.add_middleware(SecurityHeadersMiddleware)

    # 2. Attach Strict CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["X-App-Token", "Content-Type", "Authorization", "Accept", "Origin"],
        expose_headers=["X-App-Token"],
        max_age=600,
    )

    # 3. Attach Session Token Auth Middleware (Protects all routes & WebSockets)
    app.add_middleware(AppTokenAuthMiddleware, session_token=session_token)

    # --------------------------------------------------------------------------
    # REST Endpoints - System & Diagnostics
    # --------------------------------------------------------------------------

    @app.get("/api/v1/health", response_model=HealthResponse)
    @app.get("/api/health", response_model=HealthResponse)
    async def health_check() -> HealthResponse:
        """Health check endpoint protected by X-App-Token."""
        return HealthResponse(
            status="ok",
            app=cfg.APP_NAME,
            version=cfg.APP_VERSION,
            timestamp=time.time(),
        )

    @app.get("/api/v1/system/info", response_model=SystemInfoResponse)
    @app.get("/api/system/info", response_model=SystemInfoResponse)
    async def system_info() -> SystemInfoResponse:
        """System diagnostics endpoint protected by X-App-Token."""
        return SystemInfoResponse(
            app_name=cfg.APP_NAME,
            version=cfg.APP_VERSION,
            python_version=sys.version.split()[0],
            platform=sys.platform,
            host=cfg.HOST,
            port=cfg.PORT,
        )

    @app.post("/api/v1/system/validate-directory", response_model=DirectoryValidationResponse)
    @app.post("/api/system/validate-directory", response_model=DirectoryValidationResponse)
    async def validate_directory_endpoint(
        payload: DirectoryValidationRequest,
    ) -> DirectoryValidationResponse:
        """Validate a user-selected download directory against allowlisted roots (ASVS V12)."""
        try:
            resolved = validate_download_directory(
                target_path=payload.path,
                allowed_roots=allowed_download_roots,
            )
            return DirectoryValidationResponse(valid=True, resolved_path=str(resolved))
        except PathTraversalError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Path Traversal Validation Failed: {err}",
            ) from err

    # --------------------------------------------------------------------------
    # REST Endpoints - Download Tasks & Queue Management (OWASP ASVS V5 & V12)
    # --------------------------------------------------------------------------

    @app.post(
        "/api/tasks",
        response_model=TaskProgress,
        status_code=status.HTTP_201_CREATED,
    )
    @app.post(
        "/api/v1/tasks",
        response_model=TaskProgress,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_download_task(payload: CreateDownloadTaskRequest) -> TaskProgress:
        """Enqueue a new YouTube download or MP3 extraction task (ASVS V5 & V12)."""
        try:
            return task_manager.enqueue_task(payload)
        except PathTraversalError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target directory validation failed: {err}",
            ) from err
        except ValueError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(err),
            ) from err
        except Exception as err:
            logger.error("Failed to enqueue download task: %s", err, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Internal error enqueuing download task.",
            ) from err

    @app.get("/api/tasks", response_model=TaskListResponse)
    @app.get("/api/v1/tasks", response_model=TaskListResponse)
    async def list_download_tasks() -> TaskListResponse:
        """Fetch current snapshots of all registered download tasks."""
        return TaskListResponse(tasks=task_manager.get_all_tasks())

    @app.get("/api/tasks/{task_id}", response_model=TaskProgress)
    @app.get("/api/v1/tasks/{task_id}", response_model=TaskProgress)
    async def get_download_task(task_id: str) -> TaskProgress:
        """Fetch details and current progress of a specific task."""
        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task '{task_id}' not found.",
            )
        return task

    @app.delete("/api/tasks/{task_id}", response_model=TaskCancelResponse)
    @app.delete("/api/v1/tasks/{task_id}", response_model=TaskCancelResponse)
    async def cancel_download_task(task_id: str) -> TaskCancelResponse:
        """Cancel a queued or active download task."""
        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task '{task_id}' not found.",
            )

        cancelled = task_manager.cancel_task(task_id)
        msg = (
            "Task cancelled successfully."
            if cancelled
            else "Task is already in a terminal state (completed, failed, or previously cancelled)."
        )
        return TaskCancelResponse(task_id=task_id, cancelled=cancelled, message=msg)

    # --------------------------------------------------------------------------
    # WebSocket Endpoints - Real-time Progress Streaming (ASVS V13)
    # --------------------------------------------------------------------------

    async def _handle_progress_websocket(websocket: WebSocket) -> None:
        """Internal handler managing WebSocket client connection and event lifecycle."""
        await ws_manager.connect(websocket)
        try:
            # Immediately send initial snapshot of all tasks to new subscriber
            tasks = task_manager.get_all_tasks()
            await websocket.send_json({
                "event": "snapshot",
                "tasks": [t.model_dump() for t in tasks],
            })

            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type", "")
                if msg_type == "ping":
                    await websocket.send_json({"type": "pong", "timestamp": time.time()})
                else:
                    await websocket.send_json({
                        "type": "ack",
                        "received": msg_type,
                        "timestamp": time.time(),
                    })
        except WebSocketDisconnect:
            await ws_manager.disconnect(websocket)
        except Exception as err:
            logger.error("WebSocket unhandled connection error: %s", err)
            await ws_manager.disconnect(websocket)

    @app.websocket("/ws/progress")
    async def progress_websocket_endpoint(websocket: WebSocket) -> None:
        """Primary real-time per-file download progress WebSocket stream."""
        await _handle_progress_websocket(websocket)

    @app.websocket("/ws")
    async def general_websocket_endpoint(websocket: WebSocket) -> None:
        """General bidirectional WebSocket stream (alias to /ws/progress)."""
        await _handle_progress_websocket(websocket)

    return app

