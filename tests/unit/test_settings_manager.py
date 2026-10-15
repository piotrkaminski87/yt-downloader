"""Unit tests for SettingsManager: DPAPI/AES-256 persistence, serialization, and CORS/PATCH error handling."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Generator
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.server import create_app
from backend.app.settings_manager import SecureSettingsManager


@pytest.fixture
def temp_settings_path(tmp_path: Path) -> Path:
    return tmp_path / "settings.enc.json"


@pytest.fixture
def settings_mgr(temp_settings_path: Path) -> SecureSettingsManager:
    return SecureSettingsManager(storage_path=temp_settings_path)


@pytest.fixture
def auth_token() -> str:
    return "test-settings-token-12345"


@pytest.fixture
def client(auth_token: str, temp_settings_path: Path) -> Generator[TestClient, None, None]:
    cfg = Settings(session_token=auth_token, secure_cookie=False)
    # Patch settings_manager to use temp_settings_path
    with patch("backend.app.server.settings_manager", SecureSettingsManager(storage_path=temp_settings_path)):
        app = create_app(session_token=auth_token, app_settings=cfg)
        with TestClient(app) as test_client:
            yield test_client


class TestSettingsManagerPersistenceAndSerialization:
    """Test persistence, encryption modes, and serialization in SecureSettingsManager."""

    def test_default_settings_initialization(self, settings_mgr: SecureSettingsManager) -> None:
        """New manager initializes with default settings."""
        settings = settings_mgr.get_all()
        assert settings["folder_template"] == "flat"
        assert settings["default_mode"] == "mp3"
        assert settings["default_audio_bitrate"] == "320"
        assert settings["default_video_quality"] == "1080p"
        assert settings["embed_metadata"] is True
        assert settings["normalize_audio"] is False

    def test_persistence_roundtrip(self, temp_settings_path: Path) -> None:
        """Modified settings persist across manager instances."""
        mgr1 = SecureSettingsManager(storage_path=temp_settings_path)
        mgr1.set_setting("default_audio_bitrate", "192")
        mgr1.set_setting("proxy_url", "socks5://127.0.0.1:9050")

        # Second instance loads from same file
        mgr2 = SecureSettingsManager(storage_path=temp_settings_path)
        assert mgr2.get_setting("default_audio_bitrate") == "192"
        # Sensitive proxy URL is retained in storage
        assert mgr2.get_setting("proxy_url") == "socks5://127.0.0.1:9050"

    def test_bulk_update_and_masking(self, settings_mgr: SecureSettingsManager) -> None:
        """Updating multiple settings and requesting masked dictionary."""
        settings_mgr.update({
            "default_video_quality": "720p",
            "proxy_url": "http://user:secretpass@proxy.example.com:8080",
        })

        masked = settings_mgr.get_all(mask_sensitive=True)
        assert masked["default_video_quality"] == "720p"
        assert "secretpass" not in masked["proxy_url"]
        assert "********" in masked["proxy_url"]

    def test_reset_defaults(self, settings_mgr: SecureSettingsManager) -> None:
        """Reset restores original default configuration."""
        settings_mgr.set_setting("default_video_quality", "480p")
        res = settings_mgr.reset_to_defaults()
        assert res["default_video_quality"] == "1080p"
        assert settings_mgr.get_setting("default_video_quality") == "1080p"


class TestSettingsApiEndpointsAndCORS:
    """Test API behavior for settings endpoints, authentication, validation, and CORS."""

    def test_get_settings_unauthorized(self, client: TestClient) -> None:
        """GET /api/settings without token returns 403 Forbidden."""
        res = client.get("/api/settings")
        assert res.status_code == 403

    def test_get_settings_authorized(self, client: TestClient, auth_token: str) -> None:
        """GET /api/settings with token returns masked settings."""
        res = client.get("/api/settings", headers={"X-App-Token": auth_token})
        assert res.status_code == 200
        data = res.json()
        assert "folder_template" in data
        assert data["folder_template"] == "flat"

    def test_patch_settings_success(self, client: TestClient, auth_token: str) -> None:
        """PATCH /api/settings updates settings and returns updated payload."""
        payload = {
            "default_audio_bitrate": "192",
            "embed_metadata": False,
            "default_mode": "video",
        }
        res = client.patch(
            "/api/settings",
            json=payload,
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["default_audio_bitrate"] == "192"
        assert data["embed_metadata"] is False
        assert data["default_mode"] == "video"
        assert data["default_format"] == "video"

    def test_patch_settings_accepts_mp4_alias(self, client: TestClient, auth_token: str) -> None:
        """PATCH /api/settings accepts mp4 as default_format and saves mode as video."""
        payload = {
            "default_format": "mp4",
        }
        res = client.patch(
            "/api/settings",
            json=payload,
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["default_mode"] == "video"
        assert data["default_format"] == "video"


    def test_patch_settings_invalid_proxy_rejected(self, client: TestClient, auth_token: str) -> None:
        """PATCH /api/settings rejects non-http/socks proxy URLs with 422 Unprocessable Entity."""
        res = client.patch(
            "/api/settings",
            json={"proxy_url": "ftp://malicious-server.com"},
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 422

    def test_cors_options_preflight(self, client: TestClient) -> None:
        """OPTIONS preflight request allows configured local origins and methods."""
        res = client.options(
            "/api/settings",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "X-App-Token, Content-Type",
            },
        )
        assert res.status_code == 200
        assert "access-control-allow-origin" in res.headers
        assert res.headers["access-control-allow-origin"] in ["http://127.0.0.1:5173", "*"]
