"""Backend entry point and desktop launcher for YouTube Downloader & MP3 Extractor.

Initializes the secure loopback FastAPI server with dynamic port allocation,
per-session token generation, OWASP ASVS v4.0.3 Level 2 compliance, and
launches the PyWebView desktop application window with native OS bridges.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

try:
    import uvicorn  # type: ignore[import-untyped, import-not-found]
except ImportError:
    uvicorn = None  # type: ignore

try:
    import webview  # type: ignore[import-untyped, import-not-found]
except ImportError:
    webview = None  # type: ignore

# Ensure repository root is in sys.path when executed directly
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import Settings, settings
from backend.app.security import (
    generate_self_signed_cert,
    generate_session_token,
    verify_binary_integrity,
)
from backend.app.server import (
    create_app,
    find_free_loopback_port,
    validate_loopback_host,
)

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("yt_downloader.main")


class DesktopApi:
    """Native bridge API exposed to the PyWebView JavaScript runtime.

    Provides secure OS folder selection and file manager navigation
    without exposing direct command execution or shell access to the web context.
    """

    def __init__(self, token: str, window: Any | None = None) -> None:
        self._token = token
        self._window = window

    def set_window(self, window: Any) -> None:
        """Bind the active pywebview window instance."""
        self._window = window

    def get_auth_token(self) -> str:
        """Return the cryptographically generated per-session authentication token."""
        return self._token

    def select_folder(self, initial_dir: str | None = None) -> str | None:
        """Prompt user with native directory picker dialog and return selected path."""
        target_dir = initial_dir or str(Path.home() / "Downloads")
        from backend.app.server import prompt_folder_dialog

        return prompt_folder_dialog(target_dir)

    def open_folder(self, folder_path: str) -> bool:
        """Safely open destination download folder in OS native file explorer (OWASP ASVS V12)."""
        if not folder_path:
            return False
        try:
            resolved_path = Path(folder_path).resolve()
            if not resolved_path.exists() or not resolved_path.is_dir():
                logger.warning("Attempted to open non-existent folder: %s", folder_path)
                return False

            logger.info("Opening folder in file explorer: %s", resolved_path)
            if sys.platform == "win32":
                os.startfile(str(resolved_path))  # nosec B606
            elif sys.platform == "darwin":
                import subprocess  # nosec B404

                open_bin = shutil.which("open") or "/usr/bin/open"
                subprocess.run([open_bin, str(resolved_path)], check=True)  # nosec B603
            else:
                import subprocess  # nosec B404

                xdg_bin = shutil.which("xdg-open") or "/usr/bin/xdg-open"
                subprocess.run([xdg_bin, str(resolved_path)], check=True)  # nosec B603
            return True
        except Exception as exc:
            logger.error("Failed opening folder %s: %s", folder_path, exc)
            return False


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments for desktop launcher."""
    parser = argparse.ArgumentParser(
        description="YouTube Downloader & MP3 Extractor - Secure Desktop Application"
    )
    parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Strict loopback host to bind (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="TCP port to bind (default: 0 for dynamic free port allocation)",
    )
    parser.add_argument(
        "--token",
        type=str,
        default=None,
        help="Pre-shared per-session token (default: securely generated via secrets.token_urlsafe)",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="info",
        choices=["critical", "error", "warning", "info", "debug", "trace"],
        help="Uvicorn log level",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        default=False,
        help="Run desktop window against Vite frontend development server (http://127.0.0.1:5173)",
    )
    parser.add_argument(
        "--no-ui",
        action="store_true",
        default=False,
        help="Run backend server in headless mode without launching PyWebView window",
    )
    parser.add_argument(
        "--ssl",
        action="store_true",
        default=False,
        help="Enable local TLS/HTTPS and secure WebSockets (WSS) using loopback self-signed certificate",
    )
    return parser.parse_args()


def wait_for_server(url: str, token: str, timeout: float = 10.0) -> bool:
    """Poll backend server until /api/health responds with HTTP 200 OK."""
    import ssl
    import urllib.error
    import urllib.request

    is_valid_loopback = (
        url.startswith("http://127.0.0.1:")
        or url.startswith("http://localhost:")
        or url.startswith("https://127.0.0.1:")
        or url.startswith("https://localhost:")
    )
    if not is_valid_loopback:
        raise ValueError(f"Prohibited host in server check URL: {url}")

    start_time = time.time()
    req = urllib.request.Request(
        url,
        headers={"X-App-Token": token, "User-Agent": "PyWebView-Desktop-Coordinator"},
    )
    ssl_context = None
    if url.startswith("https:"):
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE

    while time.time() - start_time < timeout:
        try:
            with urllib.request.urlopen(req, timeout=1.0, context=ssl_context) as response:  # nosec B310
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    return False


def bootstrap_server(
    host: str = "127.0.0.1",
    port: int = 0,
    session_token: str | None = None,
    log_level: str = "info",
    dev_mode: bool = False,
    no_ui: bool = False,
    use_ssl: bool = False,
) -> None:
    """Bootstrap backend server and launch PyWebView desktop window."""
    # 1. Enforce strict loopback interface (OWASP ASVS V1)
    validated_host = validate_loopback_host(host)

    # 2. Allocate dynamic free loopback port if 0 is specified
    actual_port = port if port > 0 else find_free_loopback_port(validated_host)

    # 3. Generate or validate cryptographically secure per-session token
    token = session_token if session_token else generate_session_token(32)

    # 4. Binary integrity check for ffmpeg (ASVS V10 & V14)
    ffmpeg_bin = settings.ffmpeg_path
    if ffmpeg_bin.exists():
        if settings.FFMPEG_EXPECTED_SHA256:
            if not verify_binary_integrity(ffmpeg_bin, settings.FFMPEG_EXPECTED_SHA256):
                logger.critical(
                    "Startup aborted: ffmpeg.exe binary integrity verification failed! (ASVS V10 & V14)"
                )
                sys.exit(1)
            logger.info("ffmpeg.exe integrity verified successfully (SHA-256 matched)")
        else:
            logger.info("ffmpeg.exe located at: %s", ffmpeg_bin)
    else:
        logger.warning(
            "ffmpeg.exe not found at '%s'. Note: MP3 audio extraction/compression will be disabled until placed in bin/, but the UI and URL sanitizer can be previewed.",
            ffmpeg_bin,
        )

    # 5. Local TLS/HTTPS certificate setup if SSL mode is active
    cert_path: Path | None = None
    key_path: Path | None = None
    protocol = "https" if use_ssl else "http"
    ws_protocol = "wss" if use_ssl else "ws"

    if use_ssl:
        if sys.platform == "win32":
            local_app_data = os.environ.get("LOCALAPPDATA")
            base_cert_dir = (
                Path(local_app_data)
                if local_app_data
                else Path.home() / "AppData" / "Local"
            )
        else:
            base_cert_dir = Path.home() / ".config"

        cert_dir = base_cert_dir / "YTDownloader" / "certs"
        cert_path, key_path = generate_self_signed_cert(cert_dir)
        logger.info("TLS certificate active: %s", cert_path)

    # 6. Update settings with runtime network bindings
    runtime_settings = Settings(
        HOST=validated_host,
        PORT=actual_port,
        SESSION_TOKEN=token,
    )

    # 7. Instantiate hardened FastAPI app
    app = create_app(session_token=token, app_settings=runtime_settings)

    # 8. Print startup connection banner for desktop coordinator
    banner = f"""
================================================================================
  YouTube Downloader & MP3 Extractor - Desktop Backend (ASVS Level 2)
================================================================================
  Host:          {validated_host}
  Port:          {actual_port}
  Base URL:      {protocol}://{validated_host}:{actual_port}
  WebSocket:     {ws_protocol}://{validated_host}:{actual_port}/ws/progress
  Session Token: {token}
  Header:        X-App-Token: {token}
  TLS/SSL:       {"Active (Self-Signed Loopback)" if use_ssl else "Disabled (Standard Loopback HTTP/WS)"}
  Mode:          {"Headless (--no-ui)" if no_ui else ("Dev UI (--dev)" if dev_mode else "Production Desktop UI")}
  Status:        LISTENING (Strict Loopback)
================================================================================
"""
    print(banner, flush=True)

    # 9. Start Uvicorn ASGI Server
    if uvicorn is None:
        logger.critical(
            "Uvicorn is not installed. Please install dependencies: pip install -r requirements.txt"
        )
        sys.exit(1)

    uvicorn_kwargs: dict[str, Any] = {
        "app": app,
        "host": validated_host,
        "port": actual_port,
        "log_level": log_level,
        "access_log": False,  # Avoid leaking query params or tokens into console logs
        "loop": "asyncio",
    }
    if use_ssl and cert_path and key_path:
        uvicorn_kwargs["ssl_certfile"] = str(cert_path)
        uvicorn_kwargs["ssl_keyfile"] = str(key_path)

    uvicorn_config = uvicorn.Config(**uvicorn_kwargs)
    server = uvicorn.Server(uvicorn_config)

    # Headless mode: run server synchronously on the main thread
    if no_ui or webview is None:
        if no_ui:
            logger.info("Running in headless mode (--no-ui). Press Ctrl+C to stop.")
        else:
            logger.warning("pywebview is not available; falling back to headless mode.")
        server.run()
        return

    # Desktop UI mode: run Uvicorn server in background daemon thread
    server_thread = threading.Thread(
        target=server.run,
        name="UvicornServerThread",
        daemon=True,
    )
    server_thread.start()

    # Wait for loopback server to be healthy
    health_url = f"{protocol}://{validated_host}:{actual_port}/api/health"
    logger.info("Waiting for backend server to become ready at %s...", health_url)
    if not wait_for_server(health_url, token=token, timeout=10.0):
        logger.critical("Backend server failed to start within timeout.")
        sys.exit(1)
    logger.info("Backend server ready.")

    # Target frontend window URL
    if dev_mode:
        window_url = f"http://127.0.0.1:5173/?token={token}&port={actual_port}"
        logger.info("Connecting desktop window to Vite dev server: %s", window_url)
    else:
        window_url = f"{protocol}://{validated_host}:{actual_port}/?token={token}&port={actual_port}"
        logger.info("Connecting desktop window to production SPA: %s", window_url)

    # Instantiate native bridge API
    desktop_api = DesktopApi(token=token)

    # Create PyWebView desktop window
    window = webview.create_window(
        title="YouTube Downloader & MP3 Compressor",
        url=window_url,
        js_api=desktop_api,
        width=1120,
        height=820,
        min_size=(860, 600),
        background_color="#0F172A",
    )
    desktop_api.set_window(window)
    try:
        from backend.app.server import set_active_webview_window
        set_active_webview_window(window)
    except Exception as exc:
        logger.debug("Failed setting active webview window: %s", exc)

    try:
        from backend.app.windows_taskbar import taskbar_manager
        taskbar_manager.bind_pywebview_window(window)
        logger.info("Bound PyWebView window to WindowsTaskbarManager")
    except Exception as tb_err:
        logger.debug("TaskbarManager binding note: %s", tb_err)

    def on_loaded() -> None:
        """Inject runtime tokens directly into window object upon navigation."""
        js_injection = (
            f"window.__APP_TOKEN__ = '{token}';\n"
            f"window.__APP_PORT__ = {actual_port};\n"
        )
        try:
            window.evaluate_js(js_injection)
        except Exception as exc:
            logger.debug("Token JS injection note: %s", exc)

    window.events.loaded += on_loaded

    # System Tray Integration & Lifecycle Management
    tray_icon = None
    is_terminating = False

    def restore_main_window(icon: Any = None, item: Any = None) -> None:
        """Restore and bring to front the desktop window."""
        try:
            window.show()
            window.restore()
            if sys.platform == "win32" and hasattr(window, "native") and window.native:
                try:
                    import win32gui
                    hwnd = int(window.native.Handle.ToInt64())
                    win32gui.ShowWindow(hwnd, 9)  # SW_RESTORE
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
        except Exception as err:
            logger.debug("Failed restoring window from tray: %s", err)

    def open_downloads_folder(icon: Any = None, item: Any = None) -> None:
        """Open default downloads folder in OS native file explorer."""
        try:
            from backend.app.settings_manager import settings_manager
            dl_dir = settings_manager.get_setting("default_download_dir") or str(Path.home() / "Downloads")
            desktop_api.open_folder(dl_dir)
        except Exception as err:
            logger.debug("Failed opening downloads from tray: %s", err)

    def exit_application(icon: Any = None, item: Any = None) -> None:
        """Completely exit application and teardown tray and window."""
        nonlocal is_terminating
        is_terminating = True
        if tray_icon:
            try:
                tray_icon.stop()
            except Exception:
                pass
        try:
            window.destroy()
        except Exception:
            pass

    # Tray initialization (Windows / pystray)
    try:
        import pystray
        from PIL import Image
        from backend.app.paths import get_bundle_dir

        icon_path = get_bundle_dir() / "assets" / "app_icon.ico"
        if icon_path.exists():
            tray_img = Image.open(icon_path)
        else:
            tray_img = Image.new("RGBA", (32, 32), color=(37, 99, 235))

        tray_menu = pystray.Menu(
            pystray.MenuItem("Otwórz", restore_main_window, default=True),
            pystray.MenuItem("Pobrane pliki", open_downloads_folder),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Zakończ", exit_application),
        )

        tray_icon = pystray.Icon(
            "YouTubeDownloader",
            tray_img,
            "YouTube Downloader",
            menu=tray_menu,
        )
        tray_icon.run_detached()
        logger.info("System tray icon initialized and running detached")
    except Exception as tray_err:
        logger.warning("Failed initializing system tray icon: %s", tray_err)

    def on_closing() -> bool:
        """Handle window close event: minimize to tray if enabled, or exit."""
        if is_terminating:
            if tray_icon:
                try:
                    tray_icon.stop()
                except Exception:
                    pass
            return True

        try:
            from backend.app.settings_manager import settings_manager
            should_minimize = settings_manager.get_setting("minimize_to_tray", True)
            if should_minimize and tray_icon:
                logger.info("Minimizing window to system tray instead of closing")
                window.hide()
                return False
        except Exception as exc:
            logger.debug("Error checking minimize_to_tray setting: %s", exc)

        if tray_icon:
            try:
                tray_icon.stop()
            except Exception:
                pass
        return True

    window.events.closing += on_closing

    # Start PyWebView native loop (blocks main thread until window is closed)
    logger.info("Starting PyWebView desktop GUI event loop...")
    try:
        webview.start(debug=dev_mode)
    finally:
        if tray_icon:
            try:
                tray_icon.stop()
            except Exception:
                pass
    logger.info("PyWebView window closed. Exiting application.")


if __name__ == "__main__":
    args = parse_arguments()
    bootstrap_server(
        host=args.host,
        port=args.port,
        session_token=args.token,
        log_level=args.log_level,
        dev_mode=args.dev,
        no_ui=args.no_ui,
        use_ssl=args.ssl,
    )
