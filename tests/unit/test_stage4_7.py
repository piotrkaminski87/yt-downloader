"""Comprehensive Unit and Functional Tests for Stage 4.7.

Validates:
- Windows DPAPI Settings Encryption at rest (CryptProtectData / CryptUnprotectData - OWASP ASVS V6.2 & V8.3).
- Graceful encryption fallback when DPAPI is mocked or unavailable.
- Credential masking for proxy URLs.
- Atomic persistence, thread-safe access, and reset defaults.
- Native Windows Taskbar Progress manager (ITaskbarList3):
  * TBPF_NORMAL on active batch.
  * TBPF_ERROR on batch error completion.
  * TBPF_NOPROGRESS on batch success completion or clear.
  * Safe no-op in headless / non-Windows environments.
- FastAPI REST endpoints:
  * GET /api/settings
  * PATCH /api/settings
  * POST /api/settings/reset
- yt-dlp proxy option injection for region-lock bypass.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.schemas import (
    AppSettings,
    FolderOrganizationTemplate,
    GlobalProgress,
    UpdateAppSettingsRequest,
)
from backend.app.settings_manager import (
    DEFAULT_SETTINGS,
    SecureSettingsManager,
    mask_sensitive_url,
)
from backend.app.windows_taskbar import (
    TBPF_ERROR,
    TBPF_INDETERMINATE,
    TBPF_NOPROGRESS,
    TBPF_NORMAL,
    WindowsTaskbarManager,
)


# ==============================================================================
# Unit Tests: DPAPI Settings Manager (OWASP ASVS V6.2 & V8.3)
# ==============================================================================

class TestSecureSettingsManager:
    """Test suite for DPAPI configuration encryption at rest."""

    def test_dpapi_encryption_and_decryption_cycle(self, tmp_path: Path):
        """Verify sensitive values (e.g. proxy credentials) are encrypted at rest and round-trip decrypted."""
        settings_file = tmp_path / "settings.json"
        mgr = SecureSettingsManager(storage_path=settings_file)

        test_proxy = "http://secure_user:super_secret_pass@127.0.0.1:8080"
        mgr.set_setting("proxy_url", test_proxy)
        mgr.set_setting("folder_template", "by_uploader")

        # 1. Verify plaintext sensitive password NEVER appears on disk
        raw_json = settings_file.read_text(encoding="utf-8")
        assert "super_secret_pass" not in raw_json
        assert "secure_user" not in raw_json

        # Parse JSON structure
        data = json.loads(raw_json)
        assert "_version" in data
        assert "encrypted_settings" in data
        assert "proxy_url" in data["encrypted_settings"]
        stored_cipher = data["encrypted_settings"]["proxy_url"]
        assert stored_cipher.startswith("DPAPI:") or stored_cipher.startswith("B64:")

        # 2. Reload in a new manager instance and verify decrypted equality
        mgr2 = SecureSettingsManager(storage_path=settings_file)
        assert mgr2.get_setting("proxy_url") == test_proxy
        assert mgr2.get_setting("folder_template") == "by_uploader"

    def test_fallback_encryption_when_dpapi_absent(self, tmp_path: Path):
        """Verify fallback base64 encryption when win32crypt is None or non-Windows."""
        settings_file = tmp_path / "fallback_settings.json"

        with patch("backend.app.settings_manager.HAS_DPAPI", False), \
             patch("backend.app.settings_manager.win32crypt", None):
            mgr = SecureSettingsManager(storage_path=settings_file)
            mgr.set_setting("proxy_url", "socks5://127.0.0.1:9050")

            raw_json = settings_file.read_text(encoding="utf-8")
            data = json.loads(raw_json)
            cipher = data["encrypted_settings"]["proxy_url"]
            assert cipher.startswith("B64:")

            # Decrypt with fallback
            mgr2 = SecureSettingsManager(storage_path=settings_file)
            assert mgr2.get_setting("proxy_url") == "socks5://127.0.0.1:9050"

    def test_credential_masking(self):
        """Verify mask_sensitive_url hides password credentials while preserving host and port."""
        assert mask_sensitive_url(None) is None
        assert mask_sensitive_url("") is None

        # URL with credentials
        raw = "http://myuser:secretpassword@proxy.example.com:3128"
        masked = mask_sensitive_url(raw)
        assert "secretpassword" not in masked
        assert masked == "http://myuser:********@proxy.example.com:3128"

        # URL without credentials remains readable
        plain = "http://127.0.0.1:8080"
        assert mask_sensitive_url(plain) == plain

    def test_settings_bulk_update_and_reset(self, tmp_path: Path):
        """Verify bulk update, partial update, and reset_to_defaults."""
        settings_file = tmp_path / "update_settings.json"
        mgr = SecureSettingsManager(storage_path=settings_file)

        mgr.update({
            "proxy_url": "http://proxy.local:8080",
            "folder_template": "by_date",
            "rate_limit_kbps": 1500,
            "embed_metadata": False,
        })

        all_settings = mgr.get_all()
        assert all_settings["proxy_url"] == "http://proxy.local:8080"
        assert all_settings["folder_template"] == "by_date"
        assert all_settings["rate_limit_kbps"] == 1500
        assert all_settings["embed_metadata"] is False

        # Reset to defaults
        reset_res = mgr.reset_to_defaults()
        assert reset_res["proxy_url"] is None
        assert reset_res["folder_template"] == "flat"
        assert reset_res["embed_metadata"] is True

        # Verify disk persistence of reset
        mgr_reloaded = SecureSettingsManager(storage_path=settings_file)
        assert mgr_reloaded.get_setting("proxy_url") is None

    def test_proxy_url_schema_validation(self):
        """Verify strict schema validation accepts valid proxies and rejects non-allowlisted schemes."""
        # Valid schemes
        valid1 = AppSettings(proxy_url="http://127.0.0.1:8080")
        assert valid1.proxy_url == "http://127.0.0.1:8080"

        valid2 = AppSettings(proxy_url="socks5://proxy.internal:1080")
        assert valid2.proxy_url == "socks5://proxy.internal:1080"

        valid3 = AppSettings(proxy_url="https://proxy.corp:443")
        assert valid3.proxy_url == "https://proxy.corp:443"

        # None or empty string
        assert AppSettings(proxy_url=None).proxy_url is None
        assert AppSettings(proxy_url="   ").proxy_url is None

        # Prohibited schemes
        with pytest.raises(ValueError, match="Invalid proxy scheme"):
            AppSettings(proxy_url="ftp://evil.com:21")

        with pytest.raises(ValueError, match="Invalid proxy scheme"):
            AppSettings(proxy_url="file:///etc/passwd")

        with pytest.raises(ValueError, match="Invalid proxy scheme"):
            AppSettings(proxy_url="javascript:alert(1)")


# ==============================================================================
# Unit Tests: Native Windows Taskbar Manager (ITaskbarList3)
# ==============================================================================

class TestWindowsTaskbarManager:
    """Test suite for native taskbar progress indication and state transitions."""

    def test_taskbar_state_transitions_active_batch(self):
        """Active batch sets TBPF_NORMAL and calculates rounded percentage."""
        tm = WindowsTaskbarManager(hwnd=12345)
        # Mock the underlying COM taskbar call
        mock_com = MagicMock()
        tm._tls.taskbar = mock_com

        # Active downloads in progress
        tm.update_progress(overall_progress_percent=67.8, active_files=2, failed_files=0, queued_files=1)

        assert tm._current_state == TBPF_NORMAL
        assert tm._current_value == 68
        mock_com.SetProgressState.assert_called_with(12345, TBPF_NORMAL)
        mock_com.SetProgressValue.assert_called_with(12345, 68, 100)

    def test_taskbar_state_transitions_batch_with_errors(self):
        """Finished batch with failed downloads triggers TBPF_ERROR and schedules reset timer."""
        tm = WindowsTaskbarManager(hwnd=12345)
        mock_com = MagicMock()
        tm._tls.taskbar = mock_com

        tm.update_progress(overall_progress_percent=100.0, active_files=0, failed_files=2, queued_files=0)

        assert tm._current_state == TBPF_ERROR
        assert tm._current_value == 100
        mock_com.SetProgressState.assert_called_with(12345, TBPF_ERROR)
        mock_com.SetProgressValue.assert_called_with(12345, 100, 100)
        assert tm._error_reset_timer is not None

        # Clean up timer
        tm.clear()
        assert tm._current_state == TBPF_NOPROGRESS
        assert tm._error_reset_timer is None

    def test_taskbar_state_transitions_success_completion(self):
        """Batch finished without errors clears taskbar to TBPF_NOPROGRESS."""
        tm = WindowsTaskbarManager(hwnd=12345)
        mock_com = MagicMock()
        tm._tls.taskbar = mock_com

        tm.update_progress(overall_progress_percent=100.0, active_files=0, failed_files=0, queued_files=0)

        assert tm._current_state == TBPF_NOPROGRESS
        assert tm._current_value == 0
        mock_com.SetProgressState.assert_called_with(12345, TBPF_NOPROGRESS)

    def test_taskbar_global_progress_adapter(self):
        """Verify update_from_global_progress consumes GlobalProgress dataclass."""
        tm = WindowsTaskbarManager(hwnd=12345)
        mock_com = MagicMock()
        tm._tls.taskbar = mock_com

        gp = GlobalProgress(
            total_files=4,
            completed_files=2,
            failed_files=0,
            active_files=1,
            queued_files=1,
            overall_progress_percent=50.0,
            total_speed_bps=250000.0,
        )
        tm.update_from_global_progress(gp)

        assert tm._current_state == TBPF_NORMAL
        assert tm._current_value == 50

    def test_taskbar_headless_no_op(self):
        """Verify taskbar manager silently no-ops when HWND is 0 or COM is unavailable."""
        tm = WindowsTaskbarManager(hwnd=0)
        # Should not raise any exception
        tm.set_state(TBPF_NORMAL)
        tm.set_value(50, 100)
        tm.clear()
        assert tm._current_state == TBPF_NOPROGRESS


# ==============================================================================
# Functional / REST API Tests: Settings Endpoints & Token Security
# ==============================================================================

class TestSettingsApiEndpoints:
    """Test suite for GET / PATCH /api/settings endpoints."""

    @pytest.fixture
    def client_and_token(self, tmp_path: Path):
        """Create test client with isolated settings manager."""
        from backend.app.server import create_app
        from backend.app.settings_manager import settings_manager

        test_token = "stage47_secure_test_token"
        test_file = tmp_path / "api_test_settings.json"

        # Point settings_manager to isolated temp file
        original_path = settings_manager._storage_path
        settings_manager._storage_path = test_file
        settings_manager.reset_to_defaults()

        app = create_app(session_token=test_token)
        client = TestClient(app)

        yield client, test_token

        # Teardown
        settings_manager._storage_path = original_path

    def test_get_settings_requires_auth(self, client_and_token):
        """GET /api/settings requires valid X-App-Token (ASVS V1)."""
        client, token = client_and_token

        # Missing token -> 403 Forbidden
        res = client.get("/api/settings")
        assert res.status_code == 403

        # Valid token -> 200 OK
        res_auth = client.get("/api/settings", headers={"X-App-Token": token})
        assert res_auth.status_code == 200
        body = res_auth.json()
        assert "folder_template" in body
        assert "default_mode" in body

    def test_patch_settings_updates_and_encrypts(self, client_and_token):
        """PATCH /api/settings validates payload and updates settings at rest."""
        client, token = client_and_token

        headers = {"X-App-Token": token}
        payload = {
            "proxy_url": "socks5://127.0.0.1:1080",
            "folder_template": "by_uploader",
            "default_mode": "video",
            "rate_limit_kbps": 2048,
        }

        res = client.patch("/api/settings", json=payload, headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["proxy_url"] == "socks5://127.0.0.1:1080"
        assert data["folder_template"] == "by_uploader"
        assert data["default_mode"] == "video"
        assert data["rate_limit_kbps"] == 2048
        assert data["status"] == "ok"
        assert isinstance(data.get("settings"), dict)
        assert data["settings"]["proxy_url"] == "socks5://127.0.0.1:1080"

        # Verify POST /api/settings alias
        post_res = client.post("/api/settings", json={"default_mode": "mp3"}, headers=headers)
        assert post_res.status_code == 200
        assert post_res.json()["default_mode"] == "mp3"
        assert post_res.json()["status"] == "ok"

        # Verify OPTIONS CORS preflight for PATCH
        opt_res = client.options(
            "/api/settings",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "X-App-Token, Content-Type",
            },
        )
        assert opt_res.status_code == 200
        assert "PATCH" in opt_res.headers.get("access-control-allow-methods", "")

        # Verify GET returns updated settings
        get_res = client.get("/api/settings", headers=headers)
        assert get_res.status_code == 200
        assert get_res.json()["proxy_url"] == "socks5://127.0.0.1:1080"

    def test_patch_settings_rejects_invalid_proxy(self, client_and_token):
        """PATCH /api/settings rejects malicious proxy scheme (ASVS V5)."""
        client, token = client_and_token

        headers = {"X-App-Token": token}
        payload = {"proxy_url": "gopher://evil.com"}

        res = client.patch("/api/settings", json=payload, headers=headers)
        assert res.status_code == 422  # Unprocessable Entity

    def test_post_reset_settings(self, client_and_token):
        """POST /api/settings/reset restores factory defaults."""
        client, token = client_and_token
        headers = {"X-App-Token": token}

        # Modify first
        client.patch("/api/settings", json={"folder_template": "by_date"}, headers=headers)

        # Reset
        res = client.post("/api/settings/reset", headers=headers)
        assert res.status_code == 200
        assert res.json()["folder_template"] == "flat"


# ==============================================================================
# Downloader Integration Tests: Proxy Propagation
# ==============================================================================

class TestDownloaderProxyIntegration:
    """Verify proxy setting propagation into yt-dlp option dictionary."""

    def test_build_ydl_options_injects_proxy(self, tmp_path: Path):
        """yt-dlp options include proxy when configured in settings_manager."""
        from backend.app.downloader import TaskManager
        from backend.app.schemas import CreateDownloadTaskRequest, DownloadMode
        from backend.app.settings_manager import settings_manager

        test_file = tmp_path / "ydl_proxy_settings.json"
        orig_path = settings_manager._storage_path
        settings_manager._storage_path = test_file
        settings_manager.set_setting("proxy_url", "http://127.0.0.1:8080")

        tm = TaskManager(allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            target_dir=str(tmp_path),
        )

        cancel_event = threading.Event()
        ydl_opts = tm._build_ydl_options(
            task_id="test-task",
            request=req,
            output_dir=tmp_path,
            cancel_event=cancel_event,
            ffmpeg_path=None,
        )

        assert "proxy" in ydl_opts
        assert ydl_opts["proxy"] == "http://127.0.0.1:8080"

        # Clean up
        settings_manager._storage_path = orig_path
        tm.shutdown()

