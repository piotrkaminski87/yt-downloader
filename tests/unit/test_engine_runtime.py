"""Unit tests for engine runtime: path resolution, yt-dlp update checks, and disk space guards."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.paths import get_bundle_dir, get_ffmpeg_dir, is_frozen
from backend.app.security import verify_sufficient_disk_space, StorageAccessError
from backend.app.server import create_app
from backend.app.updater import (
    UpdateCheckResult,
    YtDlpUpdater,
)


@pytest.fixture
def auth_token() -> str:
    return "test-engine-runtime-token-xyz"


@pytest.fixture
def client(auth_token: str) -> Generator[TestClient, None, None]:
    cfg = Settings(session_token=auth_token, secure_cookie=False)
    app = create_app(session_token=auth_token, app_settings=cfg)
    with TestClient(app) as test_client:
        yield test_client


class TestPathResolution:
    """Test dynamic path resolution across development and PyInstaller environments."""

    def test_get_bundle_dir_dev_mode(self) -> None:
        """In development mode, bundle dir resolves to project repository root."""
        with patch.object(sys, "_MEIPASS", None, create=True):
            bundle_dir = get_bundle_dir()
            assert bundle_dir.exists()
            assert (bundle_dir / "backend").is_dir()

    def test_get_bundle_dir_frozen_mode(self, tmp_path: Path) -> None:
        """In frozen mode, bundle dir resolves to sys._MEIPASS."""
        fake_meipass = tmp_path / "meipass_temp"
        fake_meipass.mkdir()
        with patch.object(sys, "_MEIPASS", str(fake_meipass), create=True):
            assert get_bundle_dir() == fake_meipass.resolve()

    def test_is_frozen(self) -> None:
        """is_frozen accurately reports sys.frozen flag."""
        with patch.object(sys, "frozen", True, create=True):
            assert is_frozen() is True
        with patch.object(sys, "frozen", False, create=True):
            assert is_frozen() is False

    def test_get_ffmpeg_dir_finds_bin(self, tmp_path: Path) -> None:
        """get_ffmpeg_dir returns directory when ffmpeg exists in bin/."""
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        suffix = ".exe" if os.name == "nt" else ""
        (bin_dir / f"ffmpeg{suffix}").write_text("fake binary")

        with patch("backend.app.paths.get_bundle_dir", return_value=tmp_path):
            result = get_ffmpeg_dir()
            assert Path(result).resolve() == bin_dir.resolve()


class TestUpdateCheckMocking:
    """Test yt-dlp update check logic and version comparison."""

    def test_get_installed_ytdlp_version(self) -> None:
        """Installed yt-dlp returns a valid version string (e.g. YYYY.MM.DD)."""
        updater = YtDlpUpdater()
        ver = updater.get_current_version()
        assert ver is not None
        assert len(ver) >= 4

    @pytest.mark.asyncio
    async def test_check_for_update_mock_newer_available(self, tmp_path: Path) -> None:
        """Mock GitHub API returning a newer release triggers update_available=True."""
        fake_release = {
            "tag_name": "2099.12.31",
            "name": "yt-dlp 2099.12.31",
            "body": "Release notes",
            "published_at": "2099-12-31T00:00:00Z",
            "assets": [
                {
                    "name": "yt-dlp.exe",
                    "browser_download_url": "https://github.com/yt-dlp/yt-dlp/releases/download/2099.12.31/yt-dlp.exe",
                },
                {
                    "name": "SHA2-256SUMS",
                    "browser_download_url": "https://github.com/yt-dlp/yt-dlp/releases/download/2099.12.31/SHA2-256SUMS",
                },
            ],
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = fake_release

        with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = mock_resp
            updater = YtDlpUpdater(bin_dir=tmp_path)
            result: UpdateCheckResult = await updater.check_for_update(force=True)
            assert result.update_available is True
            assert result.latest_version == "2099.12.31"
            assert result.binary_url is not None
            assert result.latest_version == "2099.12.31"
            assert result.binary_url is not None


class TestDiskSpaceAndEndpoints:
    """Test disk space validation guards and /api/disk-space endpoint."""

    def test_verify_sufficient_disk_space_success(self, tmp_path: Path) -> None:
        """Sufficient free space passes without raising error."""
        verify_sufficient_disk_space(tmp_path, min_free_mb=1)

    def test_verify_sufficient_disk_space_insufficient_raises(self, tmp_path: Path) -> None:
        """Demanding impossibly huge disk space raises StorageAccessError."""
        with pytest.raises(StorageAccessError):
            verify_sufficient_disk_space(tmp_path, min_free_mb=999_999_999)

    def test_api_disk_space_endpoint(
        self, client: TestClient, auth_token: str
    ) -> None:
        """GET /api/system/disk-space returns free disk space for default allowlisted folder."""
        res = client.get(
            "/api/system/disk-space",
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 200
        data = res.json()
        assert "free_bytes" in data
        assert "free_mb" in data
        assert "total_mb" in data
        assert "percent_free" in data
