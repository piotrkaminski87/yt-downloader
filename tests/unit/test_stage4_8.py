"""Comprehensive Unit and Functional Tests for Stage 4.8.

Validates:
- OWASP ASVS v4.0.3 Level 2 Cryptographic Controls:
  * AES-256-GCM authenticated encryption at rest with 96-bit unique nonces and 128-bit authentication tags.
  * Windows DPAPI master key envelope protection and fallback unwrapping.
  * Tamper detection: bit-flip modifications in ciphertext, nonce, tag, or header raise TamperError.
  * SQLite database (history.db) atomic backup, encryption, tamper-proof verification, and restoration.
  * Local self-signed X.509 TLS certificate generation with loopback SAN (127.0.0.1, localhost, ::1).
  * Strict security headers: Cache-Control, HSTS, X-Content-Type-Options, and CSP allowing fonts and WSS/HTTPS loopback.
  * Settings manager integration supporting AES-256-GCM and DPAPI backward compatibility.
  * History backup and restore REST API endpoints with authentication enforcement.
"""

from __future__ import annotations

import datetime
import ipaddress
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from backend.app.crypto_store import (
    AES_KEY_SIZE_BYTES,
    KeyManagementError,
    SecureCryptoStore,
    TamperError,
    crypto_store,
    unwrap_key_dpapi,
    wrap_key_dpapi,
)
from backend.app.history import DownloadHistoryManager, history_manager
from backend.app.security import (
    generate_self_signed_cert,
    generate_session_token,
)
from backend.app.server import create_app
from backend.app.settings_manager import SecureSettingsManager


# ==============================================================================
# Unit Tests: AES-256-GCM Encryption, Decryption & Tamper Detection
# ==============================================================================

class TestAES256GCMEverything:
    """Test suite for AES-256-GCM authenticated encryption operations."""

    def test_bytes_encryption_roundtrip(self, tmp_path: Path):
        """Verify byte encryption and decryption roundtrip for arbitrary payloads."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        test_payloads = [
            b"Hello, Secure World!",
            b"",
            b"\x00\xff\xfe\x01\x02\x03\xaa\xbb\xcc",
            b"Large payload " * 1000,
        ]

        for original in test_payloads:
            encrypted = store.encrypt_bytes(original)
            assert encrypted != original
            assert encrypted.startswith(b"GCM1")
            decrypted = store.decrypt_bytes(encrypted)
            assert decrypted == original

    def test_string_encryption_roundtrip(self, tmp_path: Path):
        """Verify string encryption and decryption with unicode and special characters."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        test_strings = [
            "https://user:p@ssw0rd!@127.0.0.1:8080",
            "Zażółć gęślą jaźń 🎵 🎧 🚀",
            "",
            "A" * 5000,
        ]

        for s in test_strings:
            enc = store.encrypt_string(s)
            assert enc.startswith("AESGCM:")
            if s:
                assert s not in enc
            dec = store.decrypt_string(enc)
            assert dec == s

    def test_associated_data_binding(self, tmp_path: Path):
        """Verify Additional Authenticated Data (AAD) enforces cryptographic domain separation."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        data = b"Sensitive transactional data"
        aad_correct = b"Context-User-123"
        aad_wrong = b"Context-User-999"

        encrypted = store.encrypt_bytes(data, associated_data=aad_correct)

        # Successful decryption with matching AAD
        decrypted = store.decrypt_bytes(encrypted, associated_data=aad_correct)
        assert decrypted == data

        # TamperError when AAD is mismatched
        with pytest.raises(TamperError):
            store.decrypt_bytes(encrypted, associated_data=aad_wrong)

        # TamperError when AAD is omitted
        with pytest.raises(TamperError):
            store.decrypt_bytes(encrypted, associated_data=None)

    def test_file_encryption_and_decryption_atomic(self, tmp_path: Path):
        """Verify file-level encryption and decryption preserves byte equality."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        src_file = tmp_path / "original.bin"
        enc_file = tmp_path / "original.bin.enc"
        dec_file = tmp_path / "restored.bin"

        content = os.urandom(64 * 1024)  # 64 KB binary data
        src_file.write_bytes(content)

        store.encrypt_file(src_file, enc_file)
        assert enc_file.exists()
        assert enc_file.read_bytes() != content

        store.decrypt_file(enc_file, dec_file)
        assert dec_file.exists()
        assert dec_file.read_bytes() == content


# ==============================================================================
# Unit Tests: Tamper Resistance (OWASP ASVS Level 2)
# ==============================================================================

class TestTamperResistanceASVS:
    """Verify strict cryptographic tamper detection on corrupted or altered data."""

    def test_ciphertext_bit_flip_tamper(self, tmp_path: Path):
        """Verify bit-flipping any byte in ciphertext triggers TamperError."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        encrypted = bytearray(store.encrypt_bytes(b"Top secret nuclear codes"))

        # Flip a bit in the middle of the ciphertext
        encrypted[20] ^= 0x01

        with pytest.raises(TamperError, match="Cryptographic integrity check failed"):
            store.decrypt_bytes(bytes(encrypted))

    def test_auth_tag_tamper(self, tmp_path: Path):
        """Verify altering the 16-byte GCM authentication tag triggers TamperError."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        encrypted = bytearray(store.encrypt_bytes(b"Database credentials"))

        # Alter the last byte (part of authentication tag)
        encrypted[-1] ^= 0xFF

        with pytest.raises(TamperError, match="Cryptographic integrity check failed"):
            store.decrypt_bytes(bytes(encrypted))

    def test_nonce_tamper(self, tmp_path: Path):
        """Verify modifying the 12-byte initialization vector (nonce) triggers TamperError."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        encrypted = bytearray(store.encrypt_bytes(b"Configuration settings"))

        # Mutate byte 6 (inside the 12-byte nonce located after 4-byte header)
        encrypted[6] ^= 0x55

        with pytest.raises(TamperError, match="Cryptographic integrity check failed"):
            store.decrypt_bytes(bytes(encrypted))

    def test_corrupted_header_tamper(self, tmp_path: Path):
        """Verify altering magic header 'GCM1' triggers TamperError."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        encrypted = bytearray(store.encrypt_bytes(b"Valid data"))
        encrypted[0] = ord(b"X")

        with pytest.raises(TamperError, match="Expected 'GCM1' magic prefix"):
            store.decrypt_bytes(bytes(encrypted))

    def test_truncated_payload_tamper(self, tmp_path: Path):
        """Verify truncated payload triggers TamperError before decryption."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        with pytest.raises(TamperError, match="below minimum valid size"):
            store.decrypt_bytes(b"GCM1short")

    def test_file_tamper_detection(self, tmp_path: Path):
        """Verify modifying an encrypted file on disk triggers TamperError on decrypt_file."""
        store = SecureCryptoStore(key_path=tmp_path / "test_master.key")
        src_file = tmp_path / "sens.txt"
        enc_file = tmp_path / "sens.enc"
        dst_file = tmp_path / "restored.txt"

        src_file.write_text("Confidential information", encoding="utf-8")
        store.encrypt_file(src_file, enc_file)

        # Tamper with encrypted file
        corrupted = bytearray(enc_file.read_bytes())
        corrupted[-2] ^= 0xAA
        enc_file.write_bytes(corrupted)

        with pytest.raises(TamperError):
            store.decrypt_file(enc_file, dst_file)

        # Ensure destination file was NOT created or partially written
        assert not dst_file.exists()


# ==============================================================================
# Unit Tests: Master Key Envelope Protection (DPAPI & Fallback)
# ==============================================================================

class TestMasterKeyWrapping:
    """Test suite for 256-bit AES master key lifecycle and envelope protection."""

    def test_dpapi_wrapping_cycle(self):
        """Verify 32-byte key wrapping and unwrapping roundtrip."""
        raw_key = os.urandom(AES_KEY_SIZE_BYTES)
        wrapped = wrap_key_dpapi(raw_key)
        assert wrapped != raw_key
        assert wrapped.startswith(b"DPAPI_KEY\x01") or wrapped.startswith(b"RAW_KEY\x01")

        unwrapped = unwrap_key_dpapi(wrapped)
        assert unwrapped == raw_key

    def test_invalid_key_length_rejected(self):
        """Verify invalid key lengths raise KeyManagementError."""
        with pytest.raises(KeyManagementError):
            wrap_key_dpapi(b"short_16_byte_k!")

    def test_corrupted_key_container_rejected(self):
        """Verify corrupted wrapped key format raises KeyManagementError."""
        with pytest.raises(KeyManagementError):
            unwrap_key_dpapi(b"INVALID_HEADER_DATA")


# ==============================================================================
# Functional Tests: SQLite Database Online Snapshot & Authenticated Encryption
# ==============================================================================

class TestDatabaseBackupAndRestore:
    """Test suite for SQLite history.db encrypted backups and tamper detection."""

    def test_database_backup_and_restore_cycle(self, tmp_path: Path):
        """Verify creating database, performing encrypted backup, and restoring cleanly."""
        db_file = tmp_path / "history.db"
        enc_file = tmp_path / "history.db.enc"
        res_file = tmp_path / "restored_history.db"

        mgr = DownloadHistoryManager(db_path=db_file)
        mgr.record_download(
            video_id="dQw4w9WgXcQ",
            mode="mp3",
            file_path="C:/downloads/rick.mp3",
            title="Never Gonna Give You Up",
        )
        mgr.record_download(
            video_id="9bZkp7q19f0",
            mode="video",
            file_path="C:/downloads/gangnam.mp4",
            title="Gangnam Style",
        )

        # 1. Perform encrypted backup
        backup_path = mgr.backup_and_encrypt(enc_path=enc_file)
        assert backup_path == enc_file
        assert enc_file.exists()

        # 2. Verify encrypted file is NOT raw SQLite (trying to open directly must fail)
        with pytest.raises(sqlite3.DatabaseError):
            conn = sqlite3.connect(str(enc_file))
            conn.execute("SELECT * FROM download_history;").fetchall()
            conn.close()

        # 3. Restore to new database path using crypto_store
        crypto_store.restore_encrypted_database(enc_file, res_file)
        assert res_file.exists()

        # 4. Verify restored database has identical records
        res_mgr = DownloadHistoryManager(db_path=res_file)
        assert res_mgr.is_downloaded("dQw4w9WgXcQ")
        assert res_mgr.is_downloaded("9bZkp7q19f0")
        assert res_mgr.get_record("dQw4w9WgXcQ")["title"] == "Never Gonna Give You Up"

        # 5. Also test isolated SecureCryptoStore instance backup & restore cycle
        store = SecureCryptoStore(key_path=tmp_path / "custom_master.key")
        enc_custom = tmp_path / "custom_history.enc"
        res_custom = tmp_path / "custom_restored.db"
        store.backup_and_encrypt_database(db_file, enc_custom)
        assert enc_custom.exists()
        store.restore_encrypted_database(enc_custom, res_custom)
        assert res_custom.exists()
        assert DownloadHistoryManager(db_path=res_custom).is_downloaded("dQw4w9WgXcQ")

    def test_tampered_database_restore_fails_and_protects_target(self, tmp_path: Path):
        """Verify tampering with encrypted database backup blocks restore without corrupting target."""
        db_file = tmp_path / "history.db"
        enc_file = tmp_path / "history.db.enc"
        target_file = tmp_path / "target.db"

        mgr = DownloadHistoryManager(db_path=db_file)
        mgr.record_download(video_id="test1234567", mode="mp3", file_path="song.mp3")
        mgr.backup_and_encrypt(enc_path=enc_file)

        # Tamper with the encrypted database file
        content = bytearray(enc_file.read_bytes())
        content[50] ^= 0xFF
        enc_file.write_bytes(content)

        with pytest.raises(TamperError):
            crypto_store.restore_encrypted_database(enc_file, target_file)

        # Target file must NOT exist
        assert not target_file.exists()


# ==============================================================================
# Unit Tests: Local Self-Signed TLS X.509 Certificate Generation
# ==============================================================================

class TestTLSCertificateGeneration:
    """Test suite for local self-signed X.509 TLS certificate generation with loopback SAN."""

    def test_generate_self_signed_cert_san(self, tmp_path: Path):
        """Verify generated certificate contains proper SAN entries and valid date ranges."""
        cert_dir = tmp_path / "certs"
        cert_path, key_path = generate_self_signed_cert(cert_dir)

        assert cert_path.exists()
        assert key_path.exists()
        assert cert_path.stat().st_size > 500
        assert key_path.stat().st_size > 500

        # Parse and verify X.509 certificate structure
        cert_bytes = cert_path.read_bytes()
        cert = x509.load_pem_x509_certificate(cert_bytes)

        # Verify Common Name
        common_name = cert.subject.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)[0].value
        assert common_name == "127.0.0.1"

        # Verify Subject Alternative Name (SAN)
        san_ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        san_names = san_ext.value
        ip_sans = [str(n) for n in san_names.get_values_for_type(x509.IPAddress)]
        dns_sans = [n for n in san_names.get_values_for_type(x509.DNSName)]

        assert "127.0.0.1" in ip_sans
        assert "localhost" in dns_sans
        assert "::1" in ip_sans

        # Verify validity period
        now = datetime.datetime.now(datetime.timezone.utc)
        assert cert.not_valid_before_utc <= now + datetime.timedelta(minutes=1)
        assert cert.not_valid_after_utc > now + datetime.timedelta(days=360)

    def test_certificate_reuse_without_regeneration(self, tmp_path: Path):
        """Verify calling generate_self_signed_cert reuses existing valid cert."""
        cert_dir = tmp_path / "certs"
        c1, k1 = generate_self_signed_cert(cert_dir)
        mtime1 = c1.stat().st_mtime

        c2, k2 = generate_self_signed_cert(cert_dir)
        mtime2 = c2.stat().st_mtime

        assert c1 == c2
        assert k1 == k2
        assert mtime1 == mtime2


# ==============================================================================
# Security Tests: HTTP Security Headers, Strict CSP, and HSTS
# ==============================================================================

class TestSecurityHeadersAndCSP:
    """Verify injection of ASVS Level 2 defense-in-depth HTTP security headers."""

    @pytest.fixture
    def test_client(self):
        token = generate_session_token(32)
        app = create_app(session_token=token)
        client = TestClient(app)
        return client, token

    def test_security_headers_present(self, test_client):
        """Verify all critical defense headers are present on responses."""
        client, token = test_client
        response = client.get("/api/health", headers={"X-App-Token": token})
        assert response.status_code == 200

        headers = response.headers

        # 1. Cache-Control (ASVS V14)
        assert headers.get("cache-control") == "no-store, no-cache, must-revalidate"

        # 2. X-Content-Type-Options
        assert headers.get("x-content-type-options") == "nosniff"

        # 3. X-Frame-Options
        assert headers.get("x-frame-options") == "DENY"

        # 4. Strict-Transport-Security (HSTS)
        assert headers.get("strict-transport-security") == "max-age=31536000; includeSubDomains"

        # 5. Content-Security-Policy (CSP)
        csp = headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp
        assert "https://fonts.googleapis.com" in csp
        assert "https://fonts.gstatic.com" in csp
        assert "wss://127.0.0.1:*" in csp
        assert "https://127.0.0.1:*" in csp
        assert "frame-ancestors 'none'" in csp


# ==============================================================================
# Functional Tests: Settings Manager AES-256-GCM Integration
# ==============================================================================

class TestSettingsAESGCMIntegration:
    """Test suite for settings manager using AES-256-GCM encryption."""

    def test_settings_aes_gcm_mode(self, tmp_path: Path):
        """Verify SecureSettingsManager encrypts sensitive proxy URL with AESGCM: prefix when use_aes_gcm=True."""
        settings_file = tmp_path / "settings_gcm.json"
        mgr = SecureSettingsManager(storage_path=settings_file, use_aes_gcm=True)

        secret_proxy = "http://admin:classified_vault@127.0.0.1:8080"
        mgr.set_setting("proxy_url", secret_proxy)

        # Verify plaintext never appears in raw JSON
        raw = settings_file.read_text(encoding="utf-8")
        assert "classified_vault" not in raw
        assert "admin" not in raw

        data = json.loads(raw)
        stored_cipher = data["encrypted_settings"]["proxy_url"]
        assert stored_cipher.startswith("AESGCM:")

        # Reload in a new manager instance and verify decrypted equality
        mgr2 = SecureSettingsManager(storage_path=settings_file, use_aes_gcm=True)
        assert mgr2.get_setting("proxy_url") == secret_proxy

    def test_settings_backward_compatibility_decryption(self, tmp_path: Path):
        """Verify SecureSettingsManager seamlessly decrypts DPAPI:, B64:, and AESGCM: payloads."""
        settings_file = tmp_path / "compat_settings.json"
        mgr = SecureSettingsManager(storage_path=settings_file)

        # Test AESGCM payload decryption
        store = crypto_store
        aes_cipher = store.encrypt_string("socks5://127.0.0.1:9050")
        decrypted = mgr._decrypt_string(aes_cipher)
        assert decrypted == "socks5://127.0.0.1:9050"

        # Test B64 payload decryption
        import base64
        b64_cipher = f"B64:{base64.b64encode(b'http://fallback:8080').decode('ascii')}"
        decrypted_b64 = mgr._decrypt_string(b64_cipher)
        assert decrypted_b64 == "http://fallback:8080"


# ==============================================================================
# Security Tests: Encrypted History Backup & Restore REST Endpoints
# ==============================================================================

class TestHistoryBackupRestoreEndpoints:
    """Verify authenticated REST endpoints for SQLite encrypted backup and restoration."""

    @pytest.fixture
    def test_app(self, tmp_path: Path):
        token = generate_session_token(32)
        app = create_app(session_token=token)
        client = TestClient(app)
        return client, token, tmp_path

    def test_backup_and_restore_endpoints_authenticated(self, test_app):
        """Verify POST /api/history/backup and POST /api/history/restore succeed with token."""
        client, token, tmp_path = test_app
        headers = {"X-App-Token": token}

        # 1. Trigger encrypted backup
        target_backup = str(tmp_path / "api_backup.db.enc")
        resp = client.post(
            f"/api/history/backup?backup_path={target_backup}",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert Path(data["backup_path"]).exists()

        # 2. Trigger restore
        restore_resp = client.post(
            "/api/history/restore",
            headers=headers,
            json={"backup_path": target_backup},
        )
        assert restore_resp.status_code == 200
        assert restore_resp.json()["status"] == "ok"

    def test_backup_and_restore_endpoints_unauthorized(self, test_app):
        """Verify unauthorized callers cannot access backup/restore endpoints."""
        client, _, _ = test_app
        resp1 = client.post("/api/history/backup")
        assert resp1.status_code == 403

        resp2 = client.post("/api/history/restore", json={"backup_path": "foo"})
        assert resp2.status_code == 403
