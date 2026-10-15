"""Unit tests for native folder picker endpoints and prompt_folder_dialog integration."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.server import create_app, prompt_folder_dialog, set_active_webview_window


@pytest.fixture
def auth_token() -> str:
    return "test-folder-picker-token-abc"


@pytest.fixture
def client(auth_token: str) -> Generator[TestClient, None, None]:
    cfg = Settings(session_token=auth_token, secure_cookie=False)
    app = create_app(session_token=auth_token, app_settings=cfg)
    with TestClient(app) as test_client:
        yield test_client


class TestFolderPickerEndpointAndValidation:
    """Test /api/select-folder endpoint security, validation, and execution."""

    def test_select_folder_unauthorized(self, client: TestClient) -> None:
        """POST /api/select-folder without token returns 403 Forbidden."""
        res = client.post("/api/select-folder", json={})
        assert res.status_code == 403

    def test_select_folder_success_with_valid_dir(
        self, client: TestClient, auth_token: str, tmp_path: Path
    ) -> None:
        """Endpoint validates directory exists and returns selected folder path."""
        target_dir = str(tmp_path.resolve())
        with patch("backend.app.server.prompt_folder_dialog", return_value=target_dir):
            res = client.post(
                "/api/select-folder",
                json={"initial_dir": target_dir},
                headers={"X-App-Token": auth_token},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["selected_folder"] == target_dir
            assert data["selected_path"] == target_dir
            assert data["cancelled"] is False

    def test_select_folder_cancelled(self, client: TestClient, auth_token: str) -> None:
        """When user cancels dialog, endpoint returns cancelled=True and null paths."""
        with patch("backend.app.server.prompt_folder_dialog", return_value=None):
            res = client.post(
                "/api/select-folder",
                json={},
                headers={"X-App-Token": auth_token},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["selected_folder"] is None
            assert data["selected_path"] is None
            assert data["cancelled"] is True

    def test_select_folder_rejects_unc_path(self, client: TestClient, auth_token: str) -> None:
        """Unsafe UNC network paths are rejected."""
        unc_path = r"\\malicious-smb\share\folder"
        with patch("backend.app.server.prompt_folder_dialog", return_value=unc_path):
            res = client.post(
                "/api/select-folder",
                json={},
                headers={"X-App-Token": auth_token},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["selected_folder"] is None
            assert data["cancelled"] is True


class TestPromptFolderDialogLogic:
    """Test prompt_folder_dialog strategies."""

    def test_pywebview_window_active_success(self, tmp_path: Path) -> None:
        """When an active PyWebView window is bound, create_file_dialog is called."""
        mock_window = MagicMock()
        mock_window.create_file_dialog.return_value = (str(tmp_path),)

        set_active_webview_window(mock_window)
        try:
            chosen = prompt_folder_dialog(str(tmp_path))
            assert chosen == str(tmp_path.resolve())
            mock_window.create_file_dialog.assert_called_once()
        finally:
            set_active_webview_window(None)

    def test_pywebview_window_active_cancelled(self) -> None:
        """When active PyWebView window user cancels, returns None."""
        mock_window = MagicMock()
        mock_window.create_file_dialog.return_value = None

        set_active_webview_window(mock_window)
        try:
            chosen = prompt_folder_dialog()
            assert chosen is None
            mock_window.create_file_dialog.assert_called_once()
        finally:
            set_active_webview_window(None)


class TestOpenFolderEndpoint:
    """Test /api/system/open-folder endpoint functionality."""

    def test_open_folder_unauthorized(self, client: TestClient, tmp_path: Path) -> None:
        """POST /api/system/open-folder requires token."""
        res = client.post("/api/system/open-folder", json={"path": str(tmp_path)})
        assert res.status_code == 403

    def test_open_folder_nonexistent_returns_404(self, client: TestClient, auth_token: str) -> None:
        """Nonexistent directory returns 404 Not Found."""
        res = client.post(
            "/api/system/open-folder",
            json={"path": "C:\\Definitely\\Does\\Not\\Exist_12345"},
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 404

    def test_open_folder_empty_path_returns_400(self, client: TestClient, auth_token: str) -> None:
        """Empty path returns 400 Bad Request."""
        res = client.post(
            "/api/system/open-folder",
            json={"path": "   "},
            headers={"X-App-Token": auth_token},
        )
        assert res.status_code == 400

    def test_open_folder_success(self, client: TestClient, auth_token: str, tmp_path: Path) -> None:
        """Valid directory opens successfully."""
        with patch("os.startfile", create=True) as mock_startfile, \
             patch("subprocess.run") as mock_subproc:
            res = client.post(
                "/api/system/open-folder",
                json={"path": str(tmp_path)},
                headers={"X-App-Token": auth_token},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["opened"] is True
            assert data["path"] == str(tmp_path.resolve())
