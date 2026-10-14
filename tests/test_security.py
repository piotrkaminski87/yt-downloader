"""Comprehensive Security Test Suite (OWASP ASVS v4.0.3 Level 2).

Verifies:
- ASVS V1 & V13: Session token generation & constant-time validation
- ASVS V10 & V14: Binary integrity verification with SHA-256 chunking
- ASVS V12: Path traversal defense, allowlisting, UNC blocking, and filename sanitization
"""

import hashlib
from pathlib import Path

import pytest

from backend.app.security import (
    BinaryIntegrityError,
    PathTraversalError,
    assert_binary_integrity,
    calculate_sha256,
    generate_session_token,
    sanitize_filename,
    validate_download_directory,
    verify_app_token,
    verify_binary_integrity,
)


class TestTokenSecurity:
    """ASVS V1 & V13: Token Cryptography and Timing Attack Mitigation."""

    def test_generate_session_token_entropy(self) -> None:
        """Ensure generated tokens have sufficient entropy and URL safety."""
        token1 = generate_session_token(32)
        token2 = generate_session_token(32)

        assert isinstance(token1, str)
        assert len(token1) >= 43  # Base64url encoding of 32 bytes is ~43 chars
        assert token1 != token2

    def test_verify_app_token_valid(self) -> None:
        """Valid token must pass constant-time comparison."""
        token = generate_session_token(32)
        assert verify_app_token(token, token) is True

    def test_verify_app_token_invalid(self) -> None:
        """Mismatched, tampered, or missing tokens must fail verification."""
        token = generate_session_token(32)
        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")

        assert verify_app_token(tampered, token) is False
        assert verify_app_token("", token) is False
        assert verify_app_token(None, token) is False
        assert verify_app_token("short", token) is False


class TestPathTraversalDefense:
    """ASVS V12: File and Resources / Strict Path Traversal Defense."""

    def test_validate_download_directory_valid_subfolder(self, tmp_path: Path) -> None:
        """Ensure valid subdirectories within allowed roots are accepted."""
        allowed_root = tmp_path / "allowed_downloads"
        allowed_root.mkdir()
        sub_folder = allowed_root / "music_collection"
        sub_folder.mkdir()

        resolved = validate_download_directory(sub_folder, allowed_roots=[allowed_root])
        assert resolved == sub_folder.resolve()

    def test_validate_download_directory_blocks_traversal_parent(self, tmp_path: Path) -> None:
        """Ensure attempts to traverse out using ../ sequences are blocked."""
        allowed_root = tmp_path / "allowed"
        allowed_root.mkdir()
        forbidden = tmp_path / "system_secrets"
        forbidden.mkdir()

        # Attempt traversal using relative segments
        traversal_path = allowed_root / ".." / "system_secrets"

        with pytest.raises(PathTraversalError, match="outside allowed download locations"):
            validate_download_directory(traversal_path, allowed_roots=[allowed_root])

    def test_validate_download_directory_blocks_unc_path(self, tmp_path: Path) -> None:
        """Ensure UNC network paths are blocked to prevent NTLM credential relay attacks."""
        allowed_root = tmp_path / "allowed"
        allowed_root.mkdir()

        with pytest.raises(PathTraversalError, match="UNC network paths are strictly prohibited"):
            validate_download_directory(r"\\evil-server\share\downloads", allowed_roots=[allowed_root])

    def test_validate_download_directory_blocks_null_byte(self, tmp_path: Path) -> None:
        """Ensure null-byte injection attempts are immediately rejected."""
        allowed_root = tmp_path / "allowed"
        allowed_root.mkdir()

        with pytest.raises(PathTraversalError, match="null byte"):
            validate_download_directory("C:/downloads\x00/evil", allowed_roots=[allowed_root])

    def test_validate_download_directory_blocks_alternate_data_streams(self, tmp_path: Path) -> None:
        """Ensure Windows Alternate Data Streams are rejected."""
        allowed_root = tmp_path / "allowed"
        allowed_root.mkdir()

        with pytest.raises(PathTraversalError, match="Alternate Data Streams"):
            validate_download_directory(str(allowed_root) + ":hidden_stream", allowed_roots=[allowed_root])

    def test_sanitize_filename_removes_dangerous_chars(self) -> None:
        """Ensure dangerous characters are sanitized."""
        dirty = 'My Video: "The Best?" <2026> | Part 1/2 *Final*.mp4'
        safe = sanitize_filename(dirty)

        for char in '<>:"/\\|?*':
            assert char not in safe

    def test_sanitize_filename_protects_windows_reserved_names(self) -> None:
        """Ensure Windows device names (CON, PRN, AUX, NUL) are prefixed."""
        assert sanitize_filename("CON.mp3").startswith("safe_")
        assert sanitize_filename("aux.wav").startswith("safe_")
        assert sanitize_filename("NUL.flac").startswith("safe_")

    def test_sanitize_filename_enforces_length_limit(self) -> None:
        """Ensure excessively long filenames are safely truncated preserving extension."""
        long_name = "a" * 300 + ".mp3"
        safe = sanitize_filename(long_name, max_length=200)

        assert len(safe.encode("utf-8")) <= 200
        assert safe.endswith(".mp3")


class TestBinaryIntegrity:
    """ASVS V10 & V14: Binary Integrity & SHA-256 Verification."""

    def test_calculate_sha256_streaming(self, tmp_path: Path) -> None:
        """Ensure streaming SHA-256 calculation matches hashlib digest."""
        test_file = tmp_path / "test_binary.bin"
        content = b"Sample Binary Payload for FFmpeg Simulation" * 1024
        test_file.write_bytes(content)

        expected = hashlib.sha256(content).hexdigest()
        assert calculate_sha256(test_file) == expected

    def test_verify_binary_integrity_matching(self, tmp_path: Path) -> None:
        """Matching SHA-256 must return True."""
        binary = tmp_path / "ffmpeg.exe"
        binary.write_bytes(b"\x90\x00BinaryMockPayload\x55\xaa")
        expected_hash = hashlib.sha256(binary.read_bytes()).hexdigest()

        assert verify_binary_integrity(binary, expected_hash) is True
        # assert_binary_integrity should not raise
        assert_binary_integrity(binary, expected_hash)

    def test_verify_binary_integrity_mismatch(self, tmp_path: Path) -> None:
        """Modified binary must fail verification."""
        binary = tmp_path / "ffmpeg.exe"
        binary.write_bytes(b"CleanBinary")
        tampered_hash = hashlib.sha256(b"TamperedBinary").hexdigest()

        assert verify_binary_integrity(binary, tampered_hash) is False
        with pytest.raises(BinaryIntegrityError):
            assert_binary_integrity(binary, tampered_hash)

    def test_verify_binary_integrity_missing_file(self, tmp_path: Path) -> None:
        """Missing binary must fail gracefully."""
        non_existent = tmp_path / "ghost.exe"
        dummy_hash = "a" * 64
        assert verify_binary_integrity(non_existent, dummy_hash) is False
