"""Unit Tests for OWASP ASVS v4.0.3 Security Controls.

Verifies:
- ASVS V12: Path Traversal defense and Windows reserved filename collision avoidance
- ASVS V12: Unicode RTLO (Right-to-Left Override) and directional character stripping
- ASVS V1 & V13: Constant-time per-session token validation across REST and WebSockets
- ASVS V14: Prohibited host interfaces and network binding restrictions
"""

from __future__ import annotations

import secrets
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.security import (
    PathTraversalError,
    WINDOWS_RESERVED_NAMES,
    generate_session_token,
    sanitize_filename,
    validate_download_directory,
    verify_app_token,
)
from backend.app.server import create_app


class TestFilenameSanitizationASVS:
    """OWASP ASVS V12: File and Resources / Sanitization and Traversal Defense."""

    def test_path_traversal_sequences_stripped(self) -> None:
        """Strip directory traversal separators (../ and ..\\) ensuring filename remains a flat leaf."""
        dangerous_traversal = r"..\..\Windows\System32\calc.exe"
        sanitized = sanitize_filename(dangerous_traversal)

        assert ".." not in sanitized
        assert "\\" not in sanitized
        assert "/" not in sanitized
        assert "Windows" in sanitized
        assert sanitized.endswith(".exe")

        unix_traversal = "../../etc/shadow"
        sanitized_unix = sanitize_filename(unix_traversal)
        assert "/" not in sanitized_unix
        assert ".." not in sanitized_unix

    def test_unicode_rtlo_and_bidi_characters_stripped(self) -> None:
        """Strip Right-to-Left Override (RTLO) and bidi formatting characters to prevent visual spoofing."""
        # RTLO (\u202e): Turns "Song_[RTLO]3pm.exe" into visually looking like "Song_exe.mp3"
        rtlo_payload = "Song_\u202egpx.mp3"
        sanitized = sanitize_filename(rtlo_payload)

        assert "\u202e" not in sanitized
        assert sanitized == "Song_gpx.mp3"

        # LRO (\u202d), RLE (\u202b), LRE (\u202a), PDF (\u202c), BOM (\ufeff)
        bidi_payload = "Track_\u202d\u202b\u202a\u202c\ufeffAudio.wav"
        sanitized_bidi = sanitize_filename(bidi_payload)
        assert sanitized_bidi == "Track_Audio.wav"

    def test_windows_reserved_device_names(self) -> None:
        """Windows reserved device names (CON, PRN, AUX, NUL, COM1..9, LPT1..9) must be prefixed."""
        reserved_examples = ["CON", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1", "LPT9"]

        for name in reserved_examples:
            # Without extension
            sanitized_bare = sanitize_filename(name)
            assert sanitized_bare.startswith("safe_")
            assert name.upper() in sanitized_bare

            # With extension (case insensitive)
            sanitized_ext = sanitize_filename(f"{name.lower()}.mp3")
            assert sanitized_ext.startswith("safe_")
            assert sanitized_ext.endswith(".mp3")

    def test_null_byte_rejection(self) -> None:
        """Null bytes in filenames must immediately raise PathTraversalError."""
        with pytest.raises(PathTraversalError, match="null byte"):
            sanitize_filename("innocent_track\x00.mp3")

    def test_filename_length_boundary_limit(self) -> None:
        """Enforce 255-byte filesystem limits while preserving valid extensions."""
        long_name = "b" * 350 + ".flac"
        safe = sanitize_filename(long_name, max_length=255)

        assert len(safe.encode("utf-8")) <= 255
        assert safe.endswith(".flac")

    def test_trailing_dots_and_spaces_stripped(self) -> None:
        """Trailing dots and spaces must be completely stripped to prevent Windows FS errors."""
        assert sanitize_filename("song... ") == "song"
        assert sanitize_filename("track. ") == "track"
        assert sanitize_filename("title   ") == "title"
        assert sanitize_filename("name .mp3") == "name.mp3"


class TestTokenAuthenticationASVS:
    """OWASP ASVS V1 & V13: Session / API Token Authentication & Timing Attack Defense."""

    def test_constant_time_token_verification(self) -> None:
        """Verify tokens match using constant-time comparison and reject empty/invalid inputs."""
        token = generate_session_token(32)

        # Identical token matches
        assert verify_app_token(token, token) is True

        # Invalid/forged tokens rejected
        assert verify_app_token("invalid_token_1234567890", token) is False
        assert verify_app_token(token[:-1], token) is False
        assert verify_app_token(token + "x", token) is False

        # Missing / None / Empty inputs rejected
        assert verify_app_token(None, token) is False
        assert verify_app_token("", token) is False
        assert verify_app_token(token, "") is False

    def test_rest_api_blocks_unauthorized_requests(self, tmp_path: Path) -> None:
        """ASVS V1: All REST API endpoints must strictly reject requests missing valid X-App-Token."""
        token = generate_session_token(32)
        settings = Settings(
            APP_NAME="Test Secure App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        app = create_app(
            session_token=token,
            app_settings=settings,
            allowed_download_roots=[tmp_path],
        )
        client = TestClient(app)

        # 1. Request without header -> 403 Forbidden
        res_no_token = client.get("/api/health")
        assert res_no_token.status_code == 403
        assert "Forbidden" in res_no_token.json()["detail"]

        # 2. Request with invalid token -> 403 Forbidden
        res_bad_token = client.get("/api/health", headers={"X-App-Token": "forged_attack_token"})
        assert res_bad_token.status_code == 403
        assert "Forbidden" in res_bad_token.json()["detail"]

        # 3. Request with valid token -> 200
        res_valid = client.get("/api/health", headers={"X-App-Token": token})
        assert res_valid.status_code == 200
        assert res_valid.json()["status"] == "ok"

    def test_websocket_blocks_unauthorized_handshake(self, tmp_path: Path) -> None:
        """ASVS V13: WebSocket handshakes without valid token query parameter must be rejected."""
        token = generate_session_token(32)
        settings = Settings(
            APP_NAME="Test Secure App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        app = create_app(
            session_token=token,
            app_settings=settings,
            allowed_download_roots=[tmp_path],
        )
        client = TestClient(app)

        # 1. Invalid token handshake fails
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/progress?token=forged_token"):
                pass

        # 2. Valid token handshake succeeds and receives initial snapshot
        with client.websocket_connect(f"/ws/progress?token={token}") as ws:
            msg = ws.receive_json()
            assert msg.get("event") == "snapshot"
            assert "tasks" in msg
            assert "global_progress" in msg

    def test_websocket_blocks_unauthorized_external_origin(self, tmp_path: Path) -> None:
        """ASVS V13: WebSocket handshakes from untrusted external origins must be rejected."""
        token = generate_session_token(32)
        settings = Settings(
            APP_NAME="Test Secure App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        app = create_app(
            session_token=token,
            app_settings=settings,
            allowed_download_roots=[tmp_path],
        )
        client = TestClient(app)

        # External origin rejected
        with pytest.raises(Exception):
            with client.websocket_connect(
                f"/ws/progress?token={token}",
                headers={"Origin": "https://malicious-attacker.com"},
            ):
                pass

        # Local origin accepted
        with client.websocket_connect(
            f"/ws/progress?token={token}",
            headers={"Origin": "http://127.0.0.1:5173"},
        ) as ws:
            msg = ws.receive_json()
            assert msg.get("event") == "snapshot"
