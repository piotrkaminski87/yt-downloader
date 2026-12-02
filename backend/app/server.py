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
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Sequence, cast
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
import os
import shutil
import subprocess  # nosec B404

import yt_dlp  # type: ignore[import-untyped, import-not-found]
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app.config import Settings, get_default_download_roots, settings
from backend.app.downloader import task_manager
from backend.app.schemas import (
    AppSettings,
    AudioBitrate,
    BandwidthLimitRequest,
    BandwidthLimitResponse,
    BatchCreateTasksRequest,
    BatchCreateTasksResponse,
    BatchPreviewRequest,
    BatchPreviewResponse,
    CreateDownloadTaskRequest,
    DiskSpaceResponse,
    DownloadMode,
    FolderOrganizationTemplate,
    GlobalProgress,
    PreviewItem,
    PreviewUrlRequest,
    EngineStatusResponse,
    SanitizedUrlItem,
    SanitizeUrlsRequest,
    SanitizeUrlsResponse,
    TaskCancelResponse,
    TaskListResponse,
    TaskProgress,
    PowerActionRequest,
    PowerActionResponse,
    CheckDuplicateRequest,
    UpdateAppSettingsRequest,
    VideoQuality,
)
from backend.app.settings_manager import settings_manager
from backend.app.security import (
    PathTraversalError,
    SecurityError,
    StorageAccessError,
    ensure_ffmpeg_available,
    generate_session_token,
    validate_download_directory,
    verify_app_token,
)
from backend.app.updater import UpdateCheckResult, UpdateRunResult
from backend.app.url_sanitizer import extract_and_sanitize_youtube_urls
from backend.app.ws import ws_manager

logger = logging.getLogger("yt_downloader.server")

# ==============================================================================
# Rotating File Logger (OWASP ASVS V7.4)
# ==============================================================================
LOGS_DIR = settings.BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
_app_file_handler = RotatingFileHandler(
    LOGS_DIR / "app.log",
    maxBytes=10 * 1024 * 1024,  # 10 MB rotating threshold
    backupCount=5,
    encoding="utf-8",
)
_app_file_handler.setLevel(logging.INFO)
_app_file_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s]: %(message)s")
)
logging.getLogger("yt_downloader").addHandler(_app_file_handler)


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
                        b"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                        b"font-src 'self' https://fonts.gstatic.com data:; "
                        b"img-src 'self' data: https:; "
                        b"connect-src 'self' ws://127.0.0.1:* wss://127.0.0.1:* http://127.0.0.1:* https://127.0.0.1:*; "
                        b"object-src 'none'; "
                        b"frame-ancestors 'none'; "
                        b"base-uri 'self'; "
                        b"form-action 'self'",
                    ),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"cache-control", b"no-store, no-cache, must-revalidate"),
                    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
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

            path = scope.get("path", "")
            # Enforce strict token authentication on all API routes (/api/...)
            if path.startswith("/api"):
                headers = dict(scope.get("headers", []))
                provided_token = headers.get(b"x-app-token", b"").decode("latin-1")
                if not provided_token:
                    raw_query = scope.get("query_string", b"").decode("latin-1")
                    query_params = dict(urllib.parse.parse_qsl(raw_query))
                    provided_token = query_params.get("token") or query_params.get("x-app-token", "")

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

            # Validate WebSocket origin against loopback/native webview origins (OWASP ASVS V13)
            origin_bytes = headers.get(b"origin")
            if origin_bytes:
                origin_str = origin_bytes.decode("latin-1").strip()
                if origin_str and origin_str != "null" and not origin_str.startswith("file://"):
                    try:
                        parsed_origin = urllib.parse.urlsplit(origin_str)
                        if parsed_origin.hostname not in ("127.0.0.1", "localhost", "::1"):
                            logger.warning("Rejected unauthorized WebSocket handshake from external origin: %s", origin_str)
                            message = await receive()
                            if message["type"] == "websocket.connect":
                                await send({
                                    "type": "websocket.close",
                                    "code": 1008,  # Policy Violation / Forbidden
                                    "reason": "Forbidden: Invalid origin",
                                })
                            return
                    except Exception:
                        message = await receive()
                        if message["type"] == "websocket.connect":
                            await send({
                                "type": "websocket.close",
                                "code": 1008,
                                "reason": "Forbidden: Invalid origin",
                            })
                        return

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


class FolderSelectResponse(BaseModel):
    """Result of native OS folder selection dialog."""
    selected_folder: Optional[str] = None
    selected_path: Optional[str] = None
    cancelled: bool = False


class OpenFolderRequest(BaseModel):
    """Payload for opening directory or highlighting file in native file explorer."""
    file_path: Optional[str] = Field(default=None, description="Target file path to highlight in explorer")
    path: Optional[str] = Field(default=None, description="Target directory path to reveal")

FolderOpenRequest = OpenFolderRequest


class FolderOpenResponse(BaseModel):
    """Result of opening directory in native file explorer."""
    opened: bool = True
    path: str
    status: str = "ok"


_active_webview_window: Any = None


def set_active_webview_window(window: Any) -> None:
    """Register the active PyWebView window reference for native dialogs."""
    global _active_webview_window
    _active_webview_window = window


def get_active_webview_window() -> Any:
    """Return the active PyWebView window reference."""
    return _active_webview_window


def prompt_folder_dialog(initial_dir: Optional[str] = None) -> Optional[str]:
    """Open safe STA-isolated Windows Forms directory chooser dialog (OWASP ASVS V12)."""
    import subprocess  # nosec B404

    ps_script = (
        "[System.Reflection.Assembly]::LoadWithPartialName('System.windows.forms') | Out-Null; "
        "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$f.ShowNewFolderButton = $true; "
        "$f.Description = 'Wybierz folder docelowy'; "
    )
    if initial_dir and Path(initial_dir).is_dir():
        escaped_dir = str(Path(initial_dir).resolve()).replace("'", "''")
        ps_script += f"$f.SelectedPath = '{escaped_dir}'; "

    ps_script += "if($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){ Write-Output $f.SelectedPath }"

    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Sta", "-Command", ps_script],
            capture_output=True,
            text=True,
            creationflags=creation_flags,
            timeout=120,
            check=False,
        )
        selected = res.stdout.strip() or None
        if selected and Path(selected).is_dir():
            resolved = str(Path(selected).resolve())
            logger.info("Selected folder via STA Windows Forms dialog: %s", resolved)
            return resolved
    except Exception as exc:
        logger.warning("STA Windows Forms dialog note: %s", exc)

    return None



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

        # Asynchronously check for yt-dlp binary updates in background on startup (ASVS V10.3)
        async def background_update_check() -> None:
            try:
                from backend.app.updater import updater
                await updater.check_for_update()
            except Exception as err:
                logger.debug("Background startup update check note: %s", err)

        if not os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("DISABLE_STARTUP_UPDATE_CHECK"):
            asyncio.create_task(background_update_check())

        # Synchronize queue manager concurrency and post-queue action from settings
        try:
            persisted = settings_manager.get_all()
            if "max_concurrent_downloads" in persisted and persisted["max_concurrent_downloads"] is not None:
                task_manager.set_max_concurrent_downloads(persisted["max_concurrent_downloads"])
            if "post_queue_action" in persisted and persisted["post_queue_action"] is not None:
                task_manager.set_post_queue_action(persisted["post_queue_action"])
        except Exception as err:
            logger.debug("Queue manager settings sync note: %s", err)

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
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["*"],
        max_age=600,
    )

    # 3. Attach Session Token Auth Middleware (Protects all routes & WebSockets)
    app.add_middleware(AppTokenAuthMiddleware, session_token=session_token)

    # --------------------------------------------------------------------------
    # Global Exception Handlers (OWASP ASVS V7.4)
    # --------------------------------------------------------------------------

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        """Preserve structured HTTP errors with client-facing details."""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Catch-all unhandled exception handler logging full stack traces to rotating file."""
        correlation_id = str(uuid4())
        logger.error(
            "Unhandled server exception [Correlation-ID: %s] on %s %s: %s",
            correlation_id,
            request.method,
            request.url.path,
            exc,
            exc_info=True,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "An internal server error occurred.",
                "correlation_id": correlation_id,
            },
        )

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

    @app.get("/api/system/disk-space", response_model=DiskSpaceResponse)
    @app.get("/api/v1/system/disk-space", response_model=DiskSpaceResponse)
    async def get_disk_space(path: Optional[str] = None) -> DiskSpaceResponse:
        """Query available filesystem storage for a given or default download directory (ASVS V12.3)."""
        target_dir = path if path else str(get_default_download_roots()[0])
        try:
            resolved = validate_download_directory(
                target_path=target_dir,
                allowed_roots=allowed_download_roots,
            )
            usage = shutil.disk_usage(resolved)
            free_mb = int(usage.free // (1024 * 1024))
            total_mb = int(usage.total // (1024 * 1024))
            pct_free = round((usage.free / usage.total) * 100, 2) if usage.total > 0 else 0.0
            return DiskSpaceResponse(
                path=str(resolved),
                free_bytes=usage.free,
                free_mb=free_mb,
                total_mb=total_mb,
                percent_free=pct_free,
            )
        except (PathTraversalError, StorageAccessError) as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err

    @app.post("/api/select-folder", response_model=FolderSelectResponse)
    @app.post("/api/system/select-folder", response_model=FolderSelectResponse)
    @app.post("/api/v1/system/select-folder", response_model=FolderSelectResponse)
    async def select_folder_endpoint(
        request: Request,
        initial_dir: Optional[str] = None,
    ) -> FolderSelectResponse:
        """Prompt user with native OS folder selection dialog."""
        target_dir = initial_dir
        if not target_dir:
            try:
                body = await request.json()
                if isinstance(body, dict):
                    target_dir = body.get("initial_dir") or body.get("selected_folder") or body.get("path")
            except Exception:
                pass

        loop = asyncio.get_running_loop()
        selected = await loop.run_in_executor(None, prompt_folder_dialog, target_dir)
        if selected:
            resolved_p = Path(selected).resolve()
            # Validate that returned path exists and is a directory
            if resolved_p.exists() and resolved_p.is_dir():
                path_str = str(resolved_p)
                # Verify safe path: no null bytes, no UNC paths
                if not path_str.startswith(("\\\\", "//")) and "\x00" not in path_str:
                    logger.info("Folder selection validated: %s", path_str)
                    return FolderSelectResponse(
                        selected_folder=path_str,
                        selected_path=path_str,
                        cancelled=False,
                    )
                else:
                    logger.warning("Selected folder rejected as unsafe: %s", path_str)
        return FolderSelectResponse(selected_folder=None, selected_path=None, cancelled=True)

    @app.post("/api/open-folder", response_model=FolderOpenResponse)
    @app.post("/api/system/open-folder", response_model=FolderOpenResponse)
    @app.post("/api/v1/system/open-folder", response_model=FolderOpenResponse)
    def open_folder(req: OpenFolderRequest) -> FolderOpenResponse:
        """Safely open destination folder or highlight specific file in OS File Explorer."""
        target_file = (req.file_path or "").strip()
        target_dir = (req.path or "").strip()
        target = target_file or target_dir
        if not target:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing folder or file path.")
        path_obj = Path(target).resolve()
        path = str(path_obj)
        try:
            if path_obj.exists():
                if sys.platform == "win32":
                    import subprocess  # nosec B404
                    if path_obj.is_file():
                        # Select the file directly in Windows Explorer
                        subprocess.Popen(f'explorer /select,"{path}"')
                    else:
                        if hasattr(os, "startfile"):
                            os.startfile(path)
                        else:
                            subprocess.Popen(f'explorer "{path}"')
                elif sys.platform == "darwin":
                    import subprocess  # nosec B404
                    subprocess.run(["open", "-R" if path_obj.is_file() else path], check=True)
                else:
                    import subprocess  # nosec B404
                    dest = path if path_obj.is_dir() else str(path_obj.parent)
                    subprocess.run(["xdg-open", dest], check=True)
                return FolderOpenResponse(status="ok", opened=True, path=path)

            # Fallback to parent directory if file was moved
            if target_file:
                parent_obj = path_obj.parent
                if parent_obj.exists():
                    parent = str(parent_obj)
                    if sys.platform == "win32":
                        import subprocess  # nosec B404
                        if hasattr(os, "startfile"):
                            os.startfile(parent)
                        else:
                            subprocess.Popen(f'explorer "{parent}"')
                    elif sys.platform == "darwin":
                        import subprocess  # nosec B404
                        subprocess.run(["open", parent], check=True)
                    else:
                        import subprocess  # nosec B404
                        subprocess.run(["xdg-open", parent], check=True)
                    return FolderOpenResponse(status="ok", opened=True, path=parent)

            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File or folder not found")
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Failed opening folder/file %s: %s", path, exc)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    # --------------------------------------------------------------------------
    # REST Endpoints - URL Sanitization & Bulk Extraction (ASVS V5.1)
    # --------------------------------------------------------------------------

    @app.post("/api/sanitize-urls", response_model=SanitizeUrlsResponse)
    @app.post("/api/v1/sanitize-urls", response_model=SanitizeUrlsResponse)
    async def sanitize_urls_endpoint(payload: SanitizeUrlsRequest) -> SanitizeUrlsResponse:
        """Extract, sanitize, normalize, and deduplicate YouTube URLs from freeform text, cross-referencing history."""
        result = extract_and_sanitize_youtube_urls(payload.raw_text)
        valid_urls = result["valid_urls"]
        discarded_count = result["discarded_count"]

        from backend.app.history import history_manager
        from backend.app.url_sanitizer import parse_youtube_video_id

        items: List[SanitizedUrlItem] = []
        already_downloaded_urls: List[str] = []

        for u in valid_urls:
            parsed = urllib.parse.urlsplit(u)
            vid = parse_youtube_video_id(parsed) or ""
            is_dl = history_manager.is_downloaded(vid) if vid else False
            items.append(SanitizedUrlItem(url=u, video_id=vid, already_downloaded=is_dl))
            if is_dl:
                already_downloaded_urls.append(u)

        return SanitizeUrlsResponse(
            valid_urls=valid_urls,
            discarded_count=discarded_count,
            items=items,
            already_downloaded_count=len(already_downloaded_urls),
            already_downloaded_urls=already_downloaded_urls,
        )

    @app.post("/api/preview-batch", response_model=BatchPreviewResponse)
    @app.post("/api/v1/preview-batch", response_model=BatchPreviewResponse)
    async def preview_batch(payload: BatchPreviewRequest) -> BatchPreviewResponse:
        """Quickly preview video metadata and playlist expansion without downloading."""
        clean_result = extract_and_sanitize_youtube_urls(payload.raw_text)
        valid_urls = clean_result["valid_urls"]
        discarded_count = clean_result["discarded_count"]

        # Cap at max 50 items
        urls_to_preview = valid_urls[:50]
        items: List[PreviewItem] = []

        ydl_opts: Any = {
            "extract_flat": "in_playlist",
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
        }
        ffmpeg_loc = ensure_ffmpeg_available()
        if ffmpeg_loc:
            ydl_opts["ffmpeg_location"] = ffmpeg_loc

        with yt_dlp.YoutubeDL(cast(Any, ydl_opts)) as ydl:  # type: ignore[arg-type]
            for u in urls_to_preview:
                if len(items) >= 50:
                    break
                try:
                    info = ydl.extract_info(u, download=False)
                    if info:
                        entries = info.get("entries")
                        if entries:
                            for entry in entries:
                                if len(items) >= 50:
                                    break
                                if entry:
                                    entry_id = entry.get("id") or ""
                                    items.append(
                                        PreviewItem(
                                            url=entry.get("url") or f"https://www.youtube.com/watch?v={entry_id}",
                                            title=entry.get("title", "Untitled"),
                                            duration_seconds=entry.get("duration"),
                                            thumbnail=entry.get("thumbnail"),
                                            channel=entry.get("uploader") or entry.get("channel"),
                                        )
                                    )
                        else:
                            items.append(
                                PreviewItem(
                                    url=u,
                                    title=info.get("title", "Untitled"),
                                    duration_seconds=info.get("duration"),
                                    thumbnail=info.get("thumbnail"),
                                    channel=info.get("uploader") or info.get("channel"),
                                )
                            )
                except Exception as exc:
                    logger.debug("Failed previewing %s: %s", u, exc)
                    items.append(PreviewItem(url=u, title="Preview unavailable"))

        return BatchPreviewResponse(
            items=items,
            total_items=len(items),
            discarded_count=discarded_count,
        )

    @app.post("/api/preview", response_model=PreviewItem)
    @app.post("/api/v1/preview", response_model=PreviewItem)
    async def preview_single_url_endpoint(payload: PreviewUrlRequest) -> PreviewItem:
        """Quickly preview single YouTube video/audio metadata without downloading."""
        from backend.app.url_sanitizer import validate_youtube_url
        try:
            clean_url = validate_youtube_url(payload.url)
        except Exception as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err

        ydl_opts: Any = {
            "extract_flat": True,
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
        }
        ffmpeg_loc = ensure_ffmpeg_available()
        if ffmpeg_loc:
            ydl_opts["ffmpeg_location"] = ffmpeg_loc

        try:
            with yt_dlp.YoutubeDL(cast(Any, ydl_opts)) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                if not info:
                    return PreviewItem(url=clean_url, title="Podgląd niedostępny")

                entries = info.get("entries")
                if entries and len(entries) > 0:
                    first = entries[0] or {}
                    return PreviewItem(
                        url=clean_url,
                        title=info.get("title") or first.get("title", "Playlista"),
                        duration_seconds=first.get("duration"),
                        thumbnail=info.get("thumbnail") or first.get("thumbnail"),
                        channel=info.get("uploader") or info.get("channel") or first.get("uploader"),
                    )

                return PreviewItem(
                    url=clean_url,
                    title=info.get("title", "Untitled"),
                    duration_seconds=info.get("duration"),
                    thumbnail=info.get("thumbnail"),
                    channel=info.get("uploader") or info.get("channel"),
                )
        except Exception as exc:
            logger.debug("Quick preview failed for %s: %s", clean_url, exc)
            return PreviewItem(url=clean_url, title="Podgląd niedostępny")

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
        """Enqueue a single YouTube download or MP3 extraction task (ASVS V5 & V12)."""
        try:
            return task_manager.enqueue_task(payload)
        except StorageAccessError as err:
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=str(err),
            ) from err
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

    @app.post(
        "/api/tasks/batch",
        response_model=BatchCreateTasksResponse,
        status_code=status.HTTP_201_CREATED,
    )
    @app.post(
        "/api/v1/tasks/batch",
        response_model=BatchCreateTasksResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def batch_create_tasks_endpoint(payload: BatchCreateTasksRequest) -> BatchCreateTasksResponse:
        """Clean raw text, extract YouTube links, and enqueue all valid URLs in batch."""
        clean_result = extract_and_sanitize_youtube_urls(payload.raw_text)
        valid_urls = clean_result["valid_urls"]
        discarded_count = clean_result["discarded_count"]

        # Parse quality presets
        video_quality = VideoQuality.P1080
        audio_bitrate = AudioBitrate.B320
        if payload.quality:
            q_clean = payload.quality.strip().upper()
            if q_clean in {"720P", "1080P", "BEST"}:
                video_quality = VideoQuality(payload.quality.strip().lower())
            if q_clean in {"128", "192", "320", "V0", "V2"}:
                audio_bitrate = AudioBitrate(q_clean)

        enqueued_tasks: List[TaskProgress] = []
        try:
            for url in valid_urls:
                task_req = CreateDownloadTaskRequest(
                    url=url,
                    mode=payload.mode,
                    video_quality=video_quality,
                    audio_bitrate=audio_bitrate,
                    target_dir=payload.output_dir,
                    noplaylist=True,
                    embed_metadata=payload.embed_metadata,
                    normalize_audio=payload.normalize_audio,
                    remove_sponsors=payload.remove_sponsors,
                    split_chapters=payload.split_chapters,
                    embed_chapters=payload.embed_chapters,
                    start_time=payload.start_time,
                    end_time=payload.end_time,
                    folder_template=payload.folder_template,
                    rate_limit_kbps=payload.rate_limit_kbps,
                )
                task = task_manager.enqueue_task(task_req)
                enqueued_tasks.append(task)
        except StorageAccessError as err:
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=str(err),
            ) from err
        except PathTraversalError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(err),
            ) from err

        return BatchCreateTasksResponse(
            enqueued_count=len(enqueued_tasks),
            discarded_count=discarded_count,
            tasks=enqueued_tasks,
            global_progress=task_manager.get_global_progress(),
        )

    @app.post("/api/tasks/{task_id}/retry", response_model=TaskProgress)
    @app.post("/api/v1/tasks/{task_id}/retry", response_model=TaskProgress)
    async def retry_download_task(task_id: str) -> TaskProgress:
        """Re-enqueue a failed or cancelled download task."""
        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task '{task_id}' not found.",
            )
        try:
            retried = task_manager.retry_task(task_id)
            if not retried:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Task '{task_id}' not found.",
                )
            return retried
        except ValueError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(err),
            ) from err

    @app.get("/api/tasks", response_model=TaskListResponse)
    @app.get("/api/v1/tasks", response_model=TaskListResponse)
    async def list_download_tasks() -> TaskListResponse:
        """Fetch current snapshots of all registered download tasks and global progress."""
        return TaskListResponse(
            tasks=task_manager.get_all_tasks(),
            global_progress=task_manager.get_global_progress(),
        )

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

    @app.post("/api/tasks/{task_id}/pause", response_model=TaskProgress)
    @app.post("/api/v1/tasks/{task_id}/pause", response_model=TaskProgress)
    async def pause_download_task(task_id: str) -> TaskProgress:
        """Pause an active or queued download task while preserving partial chunks."""
        task = task_manager.pause_task(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task '{task_id}' not found.",
            )
        return task

    @app.post("/api/tasks/{task_id}/resume", response_model=TaskProgress)
    @app.post("/api/v1/tasks/{task_id}/resume", response_model=TaskProgress)
    async def resume_download_task(task_id: str) -> TaskProgress:
        """Resume a paused download task seamlessly from existing .part files."""
        task = task_manager.resume_task(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task '{task_id}' not found.",
            )
        return task

    # --------------------------------------------------------------------------
    # REST Endpoints - Bandwidth Throttling (ASVS V14)
    # --------------------------------------------------------------------------

    @app.patch("/api/settings/bandwidth", response_model=BandwidthLimitResponse)
    @app.patch("/api/v1/settings/bandwidth", response_model=BandwidthLimitResponse)
    async def update_bandwidth_limit(payload: BandwidthLimitRequest) -> BandwidthLimitResponse:
        """Update active global download bandwidth throttling limit in KB/s (0 or None for unlimited)."""
        task_manager.set_global_rate_limit(payload.rate_limit_kbps)
        return BandwidthLimitResponse(
            rate_limit_kbps=task_manager.get_global_rate_limit(),
            status="ok",
        )

    @app.get("/api/settings/bandwidth", response_model=BandwidthLimitResponse)
    @app.get("/api/v1/settings/bandwidth", response_model=BandwidthLimitResponse)
    async def get_bandwidth_limit() -> BandwidthLimitResponse:
        """Fetch active global download bandwidth throttling limit in KB/s."""
        return BandwidthLimitResponse(
            rate_limit_kbps=task_manager.get_global_rate_limit(),
            status="ok",
        )

    # --------------------------------------------------------------------------
    # REST Endpoints - Application Settings & DPAPI Storage (ASVS V6.2 & V8.3)
    # --------------------------------------------------------------------------

    @app.get("/api/settings", response_model=AppSettings)
    @app.get("/api/v1/settings", response_model=AppSettings)
    async def get_app_settings(mask_sensitive: bool = False) -> AppSettings:
        """Fetch active application settings (with optional credential masking)."""
        data = settings_manager.get_all(mask_sensitive=mask_sensitive)
        data["status"] = "ok"
        data["default_format"] = data.get("default_mode", "mp3")
        data["max_concurrent_downloads"] = task_manager.get_max_concurrent_downloads()
        data["post_queue_action"] = task_manager.get_post_queue_action()
        data["settings"] = {k: v for k, v in data.items() if k not in ("status", "settings")}
        return AppSettings(**data)

    @app.patch("/api/settings", response_model=AppSettings)
    @app.patch("/api/v1/settings", response_model=AppSettings)
    @app.post("/api/settings", response_model=AppSettings)
    @app.post("/api/v1/settings", response_model=AppSettings)
    async def update_app_settings(payload: UpdateAppSettingsRequest) -> AppSettings:
        """Update encrypted settings at rest using Windows DPAPI (ASVS V6.2 & V8.3)."""
        try:
            updates = payload.model_dump(mode="json", exclude_unset=True)

            if "default_format" in updates and "default_mode" not in updates:
                fmt = str(updates["default_format"]).lower().strip()
                updates["default_mode"] = "video" if ("video" in fmt or "mp4" in fmt) else "mp3"
            elif "default_mode" in updates and updates["default_mode"]:
                dm = str(updates["default_mode"]).lower().strip()
                updates["default_mode"] = "video" if ("video" in dm or "mp4" in dm) else "mp3"

            if "default_download_dir" in updates and updates["default_download_dir"]:
                try:
                    validate_download_directory(updates["default_download_dir"])
                except PathTraversalError as err:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid default download directory: {err}",
                    ) from err

            if "rate_limit_kbps" in updates:
                task_manager.set_global_rate_limit(updates["rate_limit_kbps"])

            if "max_concurrent_downloads" in updates and updates["max_concurrent_downloads"] is not None:
                task_manager.set_max_concurrent_downloads(updates["max_concurrent_downloads"])

            if "post_queue_action" in updates and updates["post_queue_action"] is not None:
                task_manager.set_post_queue_action(updates["post_queue_action"])

            updated_data = settings_manager.update(updates)
            updated_data["status"] = "ok"
            updated_data["default_format"] = updated_data.get("default_mode", "mp3")
            updated_data["max_concurrent_downloads"] = task_manager.get_max_concurrent_downloads()
            updated_data["post_queue_action"] = task_manager.get_post_queue_action()
            updated_data["settings"] = {k: v for k, v in updated_data.items() if k not in ("status", "settings")}
            return AppSettings(**updated_data)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Failed updating settings: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed updating settings: {exc}",
            ) from exc

    @app.post("/api/settings/reset", response_model=AppSettings)
    @app.post("/api/v1/settings/reset", response_model=AppSettings)
    async def reset_app_settings() -> AppSettings:
        """Reset all configuration settings to factory defaults."""
        data = settings_manager.reset_to_defaults()
        data["status"] = "ok"
        data["default_format"] = data.get("default_mode", "mp3")
        task_manager.set_max_concurrent_downloads(data.get("max_concurrent_downloads", 2))
        task_manager.set_post_queue_action(data.get("post_queue_action", "none"))
        data["max_concurrent_downloads"] = task_manager.get_max_concurrent_downloads()
        data["post_queue_action"] = task_manager.get_post_queue_action()
        data["settings"] = {k: v for k, v in data.items() if k not in ("status", "settings")}
        return AppSettings(**data)

    # --------------------------------------------------------------------------
    # REST Endpoints - Power Management & Post-Queue System Actions
    # --------------------------------------------------------------------------

    @app.get("/api/power/action", response_model=PowerActionResponse)
    @app.get("/api/v1/power/action", response_model=PowerActionResponse)
    async def get_power_action_endpoint() -> PowerActionResponse:
        """Get current configured post-queue power action."""
        action = task_manager.get_post_queue_action()
        return PowerActionResponse(action=action, status="ok")

    @app.post("/api/power/action", response_model=PowerActionResponse)
    @app.post("/api/v1/power/action", response_model=PowerActionResponse)
    async def set_power_action_endpoint(payload: PowerActionRequest) -> PowerActionResponse:
        """Set post-queue power action (none, quit, sleep, shutdown)."""
        clean_action = task_manager.set_post_queue_action(payload.action)
        settings_manager.update({"post_queue_action": clean_action})
        return PowerActionResponse(action=clean_action, status="ok")

    @app.post("/api/power/abort")
    @app.post("/api/v1/power/abort")
    async def abort_power_action_endpoint() -> Dict[str, Any]:
        """Abort a pending scheduled Windows shutdown."""
        from backend.app.power import abort_shutdown
        aborted = abort_shutdown()
        return {"aborted": aborted, "status": "ok"}


    # --------------------------------------------------------------------------
    # REST Endpoints - Download History & Duplicate Registry (ASVS V12)
    # --------------------------------------------------------------------------

    @app.get("/api/history")
    @app.get("/api/v1/history")
    async def get_download_history(
        search: Optional[str] = "",
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Fetch historical completed downloads with live file_exists status."""
        from backend.app.history import history_manager
        if search:
            records = history_manager.list_history(search=search, limit=limit)
        else:
            records = history_manager.list_history(limit=limit)
        return {"records": records, "count": len(records)}

    @app.post("/api/history/check-duplicate")
    @app.post("/api/v1/history/check-duplicate")
    async def check_duplicate_history(payload: CheckDuplicateRequest) -> Dict[str, Any]:
        """Check if URL or video ID was previously downloaded and return file existence."""
        from backend.app.history import history_manager
        return history_manager.check_duplicate(payload.url)

    @app.delete("/api/history/{record_id}")
    @app.delete("/api/v1/history/{record_id}")
    async def delete_history_record(record_id: str) -> Dict[str, Any]:
        """Remove a single history record without deleting physical media files."""
        from backend.app.history import history_manager
        deleted = history_manager.delete_record(record_id)
        return {"deleted": deleted, "success": deleted, "id": record_id, "status": "ok"}

    @app.delete("/api/history")
    @app.delete("/api/v1/history")
    async def clear_download_history() -> Dict[str, Any]:
        """Purge all download history records without deleting physical media files."""
        from backend.app.history import history_manager
        history_manager.clear_history()
        return {"cleared": True, "success": True, "status": "ok"}

    @app.post("/api/history/backup")
    @app.post("/api/v1/history/backup")
    async def backup_history_endpoint(backup_path: Optional[str] = None) -> Dict[str, Any]:
        """Perform AES-256-GCM encrypted snapshot backup of download history database (ASVS Level 2)."""
        from backend.app.history import history_manager
        target = Path(backup_path).resolve() if backup_path else None
        enc_file = history_manager.backup_and_encrypt(target)
        return {"backup_path": str(enc_file), "status": "ok"}

    @app.post("/api/history/restore")
    @app.post("/api/v1/history/restore")
    async def restore_history_endpoint(payload: Dict[str, str]) -> Dict[str, Any]:
        """Verify AES-256-GCM integrity tag and restore download history database from backup (ASVS Level 2)."""
        from backend.app.history import history_manager
        from backend.app.security import TamperError
        enc_path = payload.get("backup_path")
        if not enc_path:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing 'backup_path' parameter.")
        try:
            history_manager.restore_from_encrypted(enc_path)
            return {"status": "ok", "message": "History database restored successfully."}
        except TamperError as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
        except FileNotFoundError as err:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err

    # --------------------------------------------------------------------------
    # REST Endpoints - Secure yt-dlp Self-Updater (OWASP ASVS V10.3)
    # --------------------------------------------------------------------------

    @app.get("/api/update/check", response_model=UpdateCheckResult)
    @app.get("/api/v1/update/check", response_model=UpdateCheckResult)
    async def check_update_endpoint(force: bool = False) -> UpdateCheckResult:
        """Query official GitHub releases to check for newer yt-dlp versions."""
        from backend.app.updater import updater
        try:
            return await updater.check_for_update(force=force)
        except Exception as err:
            logger.warning("Failed querying yt-dlp updates: %s", err)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed checking for updates: {err}",
            ) from err

    @app.post("/api/update/run", response_model=UpdateRunResult)
    @app.post("/api/v1/update/run", response_model=UpdateRunResult)
    async def run_update_endpoint() -> UpdateRunResult:
        """Download latest yt-dlp binary, verify SHA-256 against official manifest, and install atomically."""
        from backend.app.security import BinaryIntegrityError
        from backend.app.updater import updater
        try:
            return await updater.run_update()
        except BinaryIntegrityError as err:
            logger.critical("Supply chain verification failed during update: %s", err)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(err),
            ) from err
        except Exception as err:
            logger.error("Error executing self-update: %s", err, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Self-update failed: {err}",
            ) from err

    @app.get("/api/engine/status", response_model=EngineStatusResponse)
    @app.get("/api/v1/engine/status", response_model=EngineStatusResponse)
    async def get_engine_status_endpoint(force: bool = False) -> EngineStatusResponse:
        """Query active yt-dlp engine version and check if newer release exists."""
        from backend.app.updater import updater
        current_ver = updater.get_current_version()
        try:
            check = await updater.check_for_update(force=force)
            stat = "update_available" if check.update_available else "up_to_date"
            return EngineStatusResponse(
                current_version=check.current_version,
                latest_version=check.latest_version,
                status=stat,
                release_name=check.release_name,
                published_at=check.published_at,
            )
        except Exception as exc:
            logger.debug("Failed checking remote engine release: %s", exc)
            return EngineStatusResponse(
                current_version=current_ver,
                latest_version=None,
                status="up_to_date",
            )

    @app.post("/api/engine/update", response_model=UpdateRunResult)
    @app.post("/api/v1/engine/update", response_model=UpdateRunResult)
    async def update_engine_endpoint() -> UpdateRunResult:
        """Download latest verified yt-dlp binary into local bin directory."""
        from backend.app.security import BinaryIntegrityError
        from backend.app.updater import updater
        try:
            return await updater.run_update()
        except BinaryIntegrityError as err:
            logger.critical("Supply chain verification failed during engine update: %s", err)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(err),
            ) from err
        except Exception as err:
            logger.error("Error executing engine update: %s", err, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Engine update failed: {err}",
            ) from err

    # --------------------------------------------------------------------------
    # WebSocket Endpoints - Real-time Progress Streaming (ASVS V13)
    # --------------------------------------------------------------------------

    async def _handle_progress_websocket(websocket: WebSocket) -> None:
        """Internal handler managing WebSocket client connection and event lifecycle."""
        try:
            ws_manager.set_event_loop(asyncio.get_running_loop())
        except RuntimeError:
            pass
        connected = await ws_manager.connect(websocket)
        if not connected:
            return
        try:
            # Immediately send initial snapshot of all tasks and global progress
            tasks = task_manager.get_all_tasks()
            global_progress = task_manager.get_global_progress()
            await websocket.send_json({
                "event": "snapshot",
                "tasks": [t.model_dump() for t in tasks],
                "global_progress": global_progress.model_dump(),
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

    @app.websocket("/ws")
    @app.websocket("/ws/progress")
    async def progress_websocket_endpoint(websocket: WebSocket) -> None:
        """Primary real-time per-file download progress WebSocket stream."""
        await _handle_progress_websocket(websocket)

    # --------------------------------------------------------------------------
    # Static Frontend SPA Delivery (Production Desktop Mode)
    # --------------------------------------------------------------------------
    frontend_dist = settings.BASE_DIR / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
        logger.info("Mounted static frontend SPA from %s", frontend_dist)

    return app

