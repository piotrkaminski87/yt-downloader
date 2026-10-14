"""Backend entry point for YouTube Downloader & Audio Extractor desktop app.

Initializes the secure loopback FastAPI server with dynamic port allocation,
per-session token generation, and OWASP ASVS v4.0.3 compliance.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

try:
    import uvicorn
except ImportError:
    uvicorn = None  # type: ignore

# Ensure repository root is in sys.path when executed directly
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import Settings, settings
from backend.app.security import (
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


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments for desktop launcher."""
    parser = argparse.ArgumentParser(
        description="YouTube Downloader & Audio Extractor - Secure Backend Server"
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
    return parser.parse_args()


def bootstrap_server(
    host: str = "127.0.0.1",
    port: int = 0,
    session_token: str | None = None,
    log_level: str = "info",
) -> None:
    """Bootstrap and run the desktop backend server."""
    # 1. Enforce strict loopback interface
    validated_host = validate_loopback_host(host)

    # 2. Allocate dynamic port if 0 is specified
    actual_port = port if port > 0 else find_free_loopback_port(validated_host)

    # 3. Generate or validate cryptographically secure per-session token
    token = session_token if session_token else generate_session_token(32)

    # 4. Optional startup binary integrity verification for ffmpeg
    if settings.FFMPEG_EXPECTED_SHA256:
        ffmpeg_bin = settings.ffmpeg_path
        if ffmpeg_bin.exists():
            if not verify_binary_integrity(ffmpeg_bin, settings.FFMPEG_EXPECTED_SHA256):
                logger.critical(
                    "Startup aborted: ffmpeg.exe binary integrity verification failed! (ASVS V10 & V14)"
                )
                sys.exit(1)
            logger.info("ffmpeg.exe integrity verified successfully (SHA-256 matched)")
        else:
            logger.warning(
                "ffmpeg.exe not found at %s. Ensure binary is downloaded and verified before extraction.",
                ffmpeg_bin,
            )

    # 5. Update settings with runtime network bindings
    runtime_settings = Settings(
        HOST=validated_host,
        PORT=actual_port,
        SESSION_TOKEN=token,
    )

    # 6. Instantiate hardened FastAPI app
    app = create_app(session_token=token, app_settings=runtime_settings)

    # 7. Print startup connection banner for pywebview / desktop coordinator
    banner = f"""
================================================================================
  YouTube Downloader & Audio Extractor - Desktop Backend (ASVS Level 2)
================================================================================
  Host:          {validated_host}
  Port:          {actual_port}
  Base URL:      http://{validated_host}:{actual_port}
  Session Token: {token}
  Header:        X-App-Token: {token}
  Status:        LISTENING (Strict Loopback)
================================================================================
"""
    print(banner, flush=True)

    # 8. Start Uvicorn ASGI Server
    if uvicorn is None:
        logger.critical(
            "Uvicorn is not installed. Please install dependencies: pip install -r requirements.txt"
        )
        sys.exit(1)

    uvicorn_config = uvicorn.Config(
        app=app,
        host=validated_host,
        port=actual_port,
        log_level=log_level,
        access_log=False,  # Avoid leaking query params or tokens into console logs
        loop="asyncio",
    )
    server = uvicorn.Server(uvicorn_config)
    server.run()


if __name__ == "__main__":
    args = parse_arguments()
    bootstrap_server(
        host=args.host,
        port=args.port,
        session_token=args.token,
        log_level=args.log_level,
    )
