"""Application configuration with security-first defaults (OWASP ASVS v4.0.3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

from pydantic import Field

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:
    from pydantic import BaseModel as BaseSettings  # type: ignore
    SettingsConfigDict = dict  # type: ignore


def get_default_download_roots() -> List[Path]:
    """Return default safe download directory roots for the current user."""
    home = Path.home().resolve()
    candidates = [
        home / "Downloads",
        home / "Music",
        home / "Videos",
        home / "Documents",
    ]
    # Filter to existing directories or resolve candidates safely
    return [c.resolve() for c in candidates]


class Settings(BaseSettings):
    """Immutable application settings validated via Pydantic v2."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        case_sensitive=False,
        extra="ignore",
    )

    # Core Application Metadata
    APP_NAME: str = "YouTube Downloader & Audio Extractor"
    APP_VERSION: str = "1.0.1"
    DEBUG: bool = False

    # Server Network Binding - Strictly Loopback
    HOST: str = Field(
        default="127.0.0.1",
        description="Strict loopback interface binding to prevent remote network exposure",
    )
    PORT: int = Field(
        default=0,
        description="Server listening port. 0 triggers dynamic free port allocation",
    )

    # Authentication & Security Tokens (ASVS V1 & V13)
    SESSION_TOKEN: str = Field(
        default="",
        description="Cryptographically secure per-session token for X-App-Token validation",
    )

    # CORS Allowlist - Strictly restricted to loopback and local desktop origins
    CORS_ALLOWED_ORIGINS: List[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1",
            "http://localhost",
            "http://localhost:5173",  # Vite dev server default
            "http://127.0.0.1:5173",
            "https://127.0.0.1",
            "https://localhost",
            "https://localhost:5173",
            "https://127.0.0.1:5173",
            "pywebview://",
        ]
    )

    # Paths & Directory Allowlisting (ASVS V12)
    BASE_DIR: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parent.parent.parent
    )
    BIN_DIR: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parent.parent.parent / "bin"
    )
    FFMPEG_EXECUTABLE_NAME: str = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    
    # Expected SHA-256 for ffmpeg binary (configurable, empty disables check or requires setting)
    FFMPEG_EXPECTED_SHA256: str = Field(
        default="",
        description="Expected SHA-256 hash of bin/ffmpeg binary for integrity verification",
    )

    @property
    def ffmpeg_path(self) -> Path:
        """Resolved absolute path to ffmpeg binary."""
        return (self.BIN_DIR / self.FFMPEG_EXECUTABLE_NAME).resolve()

    @property
    def default_download_dir(self) -> Path:
        """Default target folder for completed downloads."""
        path = Path.home() / "Downloads" / "YT-Downloader"
        return path.resolve()


settings = Settings()
