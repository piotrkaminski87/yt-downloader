"""Comprehensive Unit and Functional Tests for Stage 4.9.

Validates:
- OWASP ASVS v4.0.3 Level 2 (V10.3 Supply Chain & Binary Integrity):
  * Official SHA2-256SUMS manifest parser handling asterisks, whitespace, comments, and hex validation.
  * Version comparison tuples supporting date formats (YYYY.MM.DD) and semver/patch tags.
  * Asynchronous GitHub releases API querying and asset discovery.
  * Streaming download and real-time SHA-256 computation.
  * Cryptographic integrity verification: matching hash installs binary atomically.
  * Tamper detection: hash mismatch immediately deletes temporary file and raises BinaryIntegrityError.
  * FastAPI REST API endpoints GET /api/update/check and POST /api/update/run with session token authentication.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.security import BinaryIntegrityError, SecurityError, generate_session_token
from backend.app.server import create_app
from backend.app.updater import (
    UpdateCheckResult,
    UpdateRunResult,
    YtDlpUpdater,
    is_newer_version,
    parse_sha256sums_manifest,
    parse_version_tuple,
)


# ==============================================================================
# Unit Tests: Manifest Parsing & Version Comparison
# ==============================================================================

class TestManifestParserAndVersionComparison:
    """Test suite for SHA2-256SUMS parsing and yt-dlp version comparison."""

    def test_parse_version_tuple(self):
        """Verify version tuple parsing from various string formats."""
        assert parse_version_tuple("2025.02.19") == (2025, 2, 19)
        assert parse_version_tuple("v2025.03.01") == (2025, 3, 1)
        assert parse_version_tuple("2025.02.19.1") == (2025, 2, 19, 1)
        assert parse_version_tuple("2024-11-04") == (2024, 11, 4)

    def test_is_newer_version(self):
        """Verify strict ordering of release versions."""
        assert is_newer_version("2025.03.01", "2025.02.19") is True
        assert is_newer_version("2025.02.19", "2025.02.19") is False
        assert is_newer_version("2024.12.31", "2025.02.19") is False
        assert is_newer_version("v2025.02.20", "2025.02.19") is True
        assert is_newer_version("2025.02.19.1", "2025.02.19") is True

    def test_parse_sha256sums_manifest_standard_and_asterisks(self):
        """Verify parsing SHA2-256SUMS manifest with whitespace variations and binary flags."""
        sample_manifest = """
# Official SHA2-256 Checksums
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  yt-dlp
a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90 *yt-dlp.exe
1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef   yt-dlp_macos
bad_hash_too_short  yt-dlp_linux
"""
        manifest = parse_sha256sums_manifest(sample_manifest)
        assert len(manifest) == 3
        assert manifest["yt-dlp"] == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        assert manifest["yt-dlp.exe"] == "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"
        assert manifest["yt-dlp_macos"] == "1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef"
        assert "yt-dlp_linux" not in manifest


# ==============================================================================
# Functional Tests: GitHub Release Checking & Caching
# ==============================================================================

class TestUpdateCheckLogic:
    """Test suite for querying GitHub releases and asset discovery."""

    @pytest.mark.asyncio
    async def test_check_for_update_newer_available(self, tmp_path: Path):
        """Verify update check identifies newer release and extracts asset URLs."""
        updater = YtDlpUpdater(bin_dir=tmp_path / "bin")

        mock_payload = {
            "tag_name": "2025.04.01",
            "name": "yt-dlp 2025.04.01",
            "body": "Fixed YouTube cipher throttling and formats.",
            "published_at": "2025-04-01T12:00:00Z",
            "assets": [
                {
                    "name": updater._target_binary_name,
                    "browser_download_url": f"https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/{updater._target_binary_name}",
                },
                {
                    "name": "SHA2-256SUMS",
                    "browser_download_url": "https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/SHA2-256SUMS",
                },
            ],
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = mock_payload
        mock_resp.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get, \
             patch.object(updater, "get_current_version", return_value="2025.02.19"):
            mock_get.return_value = mock_resp

            result = await updater.check_for_update(force=True)

            assert result.update_available is True
            assert result.current_version == "2025.02.19"
            assert result.latest_version == "2025.04.01"
            assert result.binary_url is not None
            assert updater._target_binary_name in result.binary_url
            assert result.checksums_url is not None
            assert "SHA2-256SUMS" in result.checksums_url

    @pytest.mark.asyncio
    async def test_check_for_update_already_latest(self, tmp_path: Path):
        """Verify update check returns update_available=False when local version matches or is newer."""
        updater = YtDlpUpdater(bin_dir=tmp_path / "bin")

        mock_payload = {
            "tag_name": "2025.02.19",
            "name": "yt-dlp 2025.02.19",
            "assets": [],
        }
        mock_resp = MagicMock()
        mock_resp.json.return_value = mock_payload
        mock_resp.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get, \
             patch.object(updater, "get_current_version", return_value="2025.02.19"):
            mock_get.return_value = mock_resp

            result = await updater.check_for_update(force=True)
            assert result.update_available is False
            assert result.latest_version == "2025.02.19"


# ==============================================================================
# Security & Supply Chain Tests: SHA-256 Verification & Tamper Resistance
# ==============================================================================

class TestSupplyChainVerificationASVS:
    """Verify strict SHA-256 cryptographic supply chain verification (OWASP ASVS V10.3)."""

    @pytest.mark.asyncio
    async def test_run_update_success_with_verified_hash(self, tmp_path: Path):
        """Verify successful download, SHA-256 verification against manifest, and atomic installation."""
        bin_dir = tmp_path / "bin"
        updater = YtDlpUpdater(bin_dir=bin_dir)

        # Generate mock binary payload and calculate genuine SHA-256
        dummy_binary_bytes = b"MZ\x90\x00FAKE_WINDOWS_EXECUTABLE_CONTENT" * 100
        genuine_sha256 = hashlib.sha256(dummy_binary_bytes).hexdigest().lower()
        target_name = updater._target_binary_name

        mock_manifest_text = f"{genuine_sha256} *{target_name}\n"

        check_result = UpdateCheckResult(
            update_available=True,
            current_version="2025.02.19",
            latest_version="2025.04.01",
            binary_url=f"https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/{target_name}",
            checksums_url="https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/SHA2-256SUMS",
        )

        # Mock streaming binary chunks
        class MockStreamContext:
            async def __aenter__(self):
                stream = MagicMock()
                stream.raise_for_status = MagicMock()
                async def aiter_bytes(chunk_size=65536):
                    yield dummy_binary_bytes
                stream.aiter_bytes = aiter_bytes
                return stream

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        manifest_resp = MagicMock()
        manifest_resp.status_code = 200
        manifest_resp.text = mock_manifest_text
        manifest_resp.raise_for_status = MagicMock()

        with patch.object(updater, "check_for_update", new_callable=AsyncMock) as mock_check, \
             patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get, \
             patch("httpx.AsyncClient.stream", return_value=MockStreamContext()):
            mock_check.return_value = check_result
            mock_get.return_value = manifest_resp

            run_result = await updater.run_update()

            assert run_result.success is True
            assert run_result.latest_version == "2025.04.01"
            assert run_result.sha256 == genuine_sha256
            assert updater.binary_path.exists()
            assert updater.binary_path.read_bytes() == dummy_binary_bytes

    @pytest.mark.asyncio
    async def test_run_update_tampered_hash_triggers_abort_and_deletion(self, tmp_path: Path):
        """Verify tampered binary hash fails verification, aborts installation, and immediately purges downloaded file."""
        bin_dir = tmp_path / "bin"
        updater = YtDlpUpdater(bin_dir=bin_dir)
        target_name = updater._target_binary_name

        dummy_binary_bytes = b"COMPROMISED_MALICIOUS_PAYLOAD"
        tampered_manifest_sha256 = "0000000000000000000000000000000000000000000000000000000000000000"
        mock_manifest_text = f"{tampered_manifest_sha256} *{target_name}\n"

        check_result = UpdateCheckResult(
            update_available=True,
            current_version="2025.02.19",
            latest_version="2025.04.01",
            binary_url=f"https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/{target_name}",
            checksums_url="https://github.com/yt-dlp/yt-dlp/releases/download/2025.04.01/SHA2-256SUMS",
        )

        class MockStreamContext:
            async def __aenter__(self):
                stream = MagicMock()
                stream.raise_for_status = MagicMock()
                async def aiter_bytes(chunk_size=65536):
                    yield dummy_binary_bytes
                stream.aiter_bytes = aiter_bytes
                return stream

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        manifest_resp = MagicMock()
        manifest_resp.status_code = 200
        manifest_resp.text = mock_manifest_text
        manifest_resp.raise_for_status = MagicMock()

        with patch.object(updater, "check_for_update", new_callable=AsyncMock) as mock_check, \
             patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get, \
             patch("httpx.AsyncClient.stream", return_value=MockStreamContext()):
            mock_check.return_value = check_result
            mock_get.return_value = manifest_resp

            # Must raise BinaryIntegrityError
            with pytest.raises(BinaryIntegrityError, match="Cryptographic integrity check failed"):
                await updater.run_update()

            # Target binary must NOT exist or be replaced
            assert not updater.binary_path.exists()

            # Ensure all temporary files were wiped
            remaining_files = list(bin_dir.glob("*.tmp*"))
            assert len(remaining_files) == 0


# ==============================================================================
# REST API Tests: /api/update/check and /api/update/run
# ==============================================================================

class TestUpdateRestEndpoints:
    """Test suite for authenticated self-updater REST API endpoints."""

    @pytest.fixture
    def test_app(self):
        token = generate_session_token(32)
        app = create_app(session_token=token)
        client = TestClient(app)
        return client, token

    def test_update_check_endpoint_authenticated(self, test_app):
        """Verify GET /api/update/check returns structured UpdateCheckResult with token."""
        client, token = test_app
        mock_result = UpdateCheckResult(
            update_available=True,
            current_version="2025.02.19",
            latest_version="2025.03.15",
            release_name="yt-dlp 2025.03.15",
            release_notes="Maintenance update.",
        )

        with patch("backend.app.updater.updater.check_for_update", new_callable=AsyncMock) as mock_check:
            mock_check.return_value = mock_result

            resp = client.get("/api/update/check", headers={"X-App-Token": token})
            assert resp.status_code == 200
            data = resp.json()
            assert data["update_available"] is True
            assert data["latest_version"] == "2025.03.15"

    def test_update_check_endpoint_unauthorized(self, test_app):
        """Verify GET /api/update/check rejects unauthorized callers."""
        client, _ = test_app
        resp = client.get("/api/update/check")
        assert resp.status_code == 403

    def test_update_run_endpoint_authenticated_success(self, test_app):
        """Verify POST /api/update/run executes verified update with valid token."""
        client, token = test_app
        mock_run = UpdateRunResult(
            success=True,
            current_version="2025.03.15",
            latest_version="2025.03.15",
            binary_path="C:/Users/app/yt-dlp.exe",
            sha256="abcd" * 16,
            message="Updated successfully",
        )

        with patch("backend.app.updater.updater.run_update", new_callable=AsyncMock) as mock_run_fn:
            mock_run_fn.return_value = mock_run

            resp = client.post("/api/update/run", headers={"X-App-Token": token})
            assert resp.status_code == 200
            data = resp.json()
            assert data["success"] is True
            assert data["latest_version"] == "2025.03.15"

    def test_update_run_endpoint_integrity_conflict(self, test_app):
        """Verify POST /api/update/run returns HTTP 409 Conflict when SHA-256 check fails."""
        client, token = test_app

        with patch("backend.app.updater.updater.run_update", new_callable=AsyncMock) as mock_run_fn:
            mock_run_fn.side_effect = BinaryIntegrityError("SHA-256 hash mismatch")

            resp = client.post("/api/update/run", headers={"X-App-Token": token})
            assert resp.status_code == 409
            assert "SHA-256 hash mismatch" in resp.json()["detail"]

    def test_update_run_endpoint_unauthorized(self, test_app):
        """Verify POST /api/update/run rejects unauthorized callers."""
        client, _ = test_app
        resp = client.post("/api/update/run")
        assert resp.status_code == 403
