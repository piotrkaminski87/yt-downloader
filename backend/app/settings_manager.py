"""Windows DPAPI Settings Encryption Manager (OWASP ASVS V6.2 & V8.3).

Provides cryptographic protection at rest for sensitive desktop configurations
(e.g., HTTP/SOCKS5 proxy credentials, download preferences) using the Windows
Data Protection API (DPAPI - CryptProtectData / CryptUnprotectData).
Mitigates plaintext credential leakage from local configuration files.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Optional, Set

logger = logging.getLogger("yt_downloader.settings")

# Detect Windows DPAPI availability
try:
    import win32crypt  # type: ignore[import-untyped, import-not-found]
    HAS_DPAPI = sys.platform == "win32"
except ImportError:
    win32crypt = None
    HAS_DPAPI = False

CRYPTPROTECT_UI_FORBIDDEN = 0x01

# Allowlisted sensitive setting keys to be encrypted at rest
DEFAULT_SENSITIVE_KEYS: Set[str] = {"proxy_url"}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "proxy_url": None,
    "default_download_dir": None,
    "folder_template": "flat",
    "default_mode": "mp3",
    "default_audio_bitrate": "320",
    "default_video_quality": "1080p",
    "embed_metadata": True,
    "normalize_audio": False,
    "remove_sponsors": False,
    "split_chapters": False,
    "rate_limit_kbps": None,
    "minimize_to_tray": True,
    "enable_clipboard_monitor": True,
    "max_concurrent_downloads": 2,
    "post_queue_action": "none",
}


def mask_sensitive_url(url: Optional[str]) -> Optional[str]:
    """Safely mask password credentials in a proxy or network URL."""
    if not url:
        return None
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.password:
            netloc = f"{parsed.username}:********@{parsed.hostname}"
            if parsed.port:
                netloc += f":{parsed.port}"
            return urllib.parse.urlunsplit(
                (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
            )
        return url
    except Exception:
        return "********"


def get_default_settings_file_path() -> Path:
    """Resolve OS-appropriate persistent settings file path."""
    env_override = os.environ.get("YT_DOWNLOADER_SETTINGS_PATH")
    if env_override:
        return Path(env_override).resolve()

    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            local_app_data = os.environ.get("LOCALAPPDATA")
            base = (
                Path(local_app_data)
                if local_app_data
                else Path.home() / "AppData" / "Local"
            )
        else:
            base = Path.home() / ".config"
        app_dir = base / "YTDownloader"
    else:
        from backend.app.paths import get_bundle_dir
        app_dir = get_bundle_dir() / "data"

    try:
        app_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return app_dir / "settings.json"


class SecureSettingsManager:
    """Thread-safe manager for encrypted desktop settings using DPAPI."""

    def __init__(
        self,
        storage_path: Optional[Path | str] = None,
        sensitive_keys: Optional[Set[str]] = None,
        use_aes_gcm: bool = False,
    ) -> None:
        self._storage_path = (
            Path(storage_path).resolve()
            if storage_path
            else get_default_settings_file_path()
        )
        self._sensitive_keys = (
            set(sensitive_keys) if sensitive_keys is not None else set(DEFAULT_SENSITIVE_KEYS)
        )
        self._use_aes_gcm = use_aes_gcm
        self._lock = threading.RLock()
        self._settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    @property
    def storage_path(self) -> Path:
        """Return the active settings file path."""
        return self._storage_path

    def _encrypt_string(self, plaintext: str) -> str:
        """Encrypt a plaintext string using AES-256-GCM or Windows DPAPI / fallback."""
        if not plaintext:
            return ""

        if self._use_aes_gcm:
            from backend.app.crypto_store import crypto_store
            return crypto_store.encrypt_string(plaintext)

        raw_bytes = plaintext.encode("utf-8")
        if HAS_DPAPI and win32crypt is not None:
            try:
                cipher_bytes = win32crypt.CryptProtectData(
                    raw_bytes,
                    "YTDownloader Secure Setting",
                    None,
                    None,
                    None,
                    CRYPTPROTECT_UI_FORBIDDEN,
                )
                b64_cipher = base64.b64encode(cipher_bytes).decode("ascii")
                return f"DPAPI:{b64_cipher}"
            except Exception as exc:
                logger.warning("DPAPI encryption failed, falling back to base64: %s", exc)

        # Fallback for non-Windows or test environments
        b64_raw = base64.b64encode(raw_bytes).decode("ascii")
        return f"B64:{b64_raw}"

    def _decrypt_string(self, stored_str: str) -> Optional[str]:
        """Decrypt a stored ciphertext string using AES-256-GCM, Windows DPAPI, or fallback."""
        if not stored_str:
            return None

        if stored_str.startswith("AESGCM:"):
            from backend.app.crypto_store import crypto_store
            try:
                return crypto_store.decrypt_string(stored_str)
            except Exception as exc:
                logger.error("Failed to decrypt AESGCM payload: %s", exc)
                return None

        if stored_str.startswith("DPAPI:"):
            payload_b64 = stored_str[len("DPAPI:"):]
            try:
                cipher_bytes = base64.b64decode(payload_b64.encode("ascii"))
                if HAS_DPAPI and win32crypt is not None:
                    _, decrypted_bytes = win32crypt.CryptUnprotectData(
                        cipher_bytes,
                        None,
                        None,
                        None,
                        CRYPTPROTECT_UI_FORBIDDEN,
                    )
                    return decrypted_bytes.decode("utf-8")
            except Exception as exc:
                logger.error("Failed to decrypt DPAPI payload: %s", exc)
                return None

        if stored_str.startswith("B64:"):
            payload_b64 = stored_str[len("B64:"):]
            try:
                decrypted_bytes = base64.b64decode(payload_b64.encode("ascii"))
                return decrypted_bytes.decode("utf-8")
            except Exception as exc:
                logger.error("Failed to decode B64 fallback payload: %s", exc)
                return None

        # Return as-is if unencrypted or plain string
        return stored_str

    def load(self) -> Dict[str, Any]:
        """Load and decrypt settings from storage file."""
        with self._lock:
            if not self._storage_path.exists():
                logger.debug("Settings file does not exist at %s, using defaults", self._storage_path)
                return dict(self._settings)

            try:
                content = self._storage_path.read_text(encoding="utf-8")
                raw_data = json.loads(content)
                if not isinstance(raw_data, dict):
                    logger.warning("Invalid settings format in %s, using defaults", self._storage_path)
                    return dict(self._settings)

                # Read unencrypted settings
                stored_settings = raw_data.get("settings", {})
                for k, v in stored_settings.items():
                    if k in DEFAULT_SETTINGS and k not in self._sensitive_keys:
                        self._settings[k] = v

                # Decrypt sensitive fields
                encrypted_dict = raw_data.get("encrypted_settings", {})
                for k, v in encrypted_dict.items():
                    if k in self._sensitive_keys and isinstance(v, str):
                        self._settings[k] = self._decrypt_string(v)

                logger.debug("Successfully loaded settings from %s", self._storage_path)
            except Exception as exc:
                logger.error("Failed to load settings from %s: %s", self._storage_path, exc)

            return dict(self._settings)

    def save(self) -> None:
        """Persist encrypted settings to disk with atomic write."""
        with self._lock:
            try:
                self._storage_path.parent.mkdir(parents=True, exist_ok=True)

                plain_settings: Dict[str, Any] = {}
                encrypted_settings: Dict[str, str] = {}

                for k, v in self._settings.items():
                    if k in self._sensitive_keys:
                        if v is not None and str(v).strip():
                            encrypted_settings[k] = self._encrypt_string(str(v).strip())
                    else:
                        plain_settings[k] = v

                payload = {
                    "_version": 1,
                    "settings": plain_settings,
                    "encrypted_settings": encrypted_settings,
                }

                # Atomic write via temporary file
                tmp_path = self._storage_path.with_suffix(".tmp")
                tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                os.replace(tmp_path, self._storage_path)
                logger.debug("Persisted settings to %s", self._storage_path)
            except Exception as exc:
                logger.error("Failed to save settings to %s: %s", self._storage_path, exc)
                raise

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Retrieve a setting by key."""
        with self._lock:
            return self._settings.get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        """Update and persist a single setting."""
        with self._lock:
            self._settings[key] = value
            self.save()

    def get_all(self, mask_sensitive: bool = False) -> Dict[str, Any]:
        """Return a snapshot of all active settings."""
        with self._lock:
            result = dict(self._settings)
            if mask_sensitive:
                for k in self._sensitive_keys:
                    if k in result and result[k]:
                        result[k] = mask_sensitive_url(result[k])
            return result

    def update(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Bulk update settings and persist to disk."""
        with self._lock:
            for k, v in updates.items():
                if k in DEFAULT_SETTINGS:
                    if k in self._sensitive_keys and v == "":
                        self._settings[k] = None
                    else:
                        self._settings[k] = v
            self.save()
            return dict(self._settings)

    def reset_to_defaults(self) -> Dict[str, Any]:
        """Reset all settings to default values and persist."""
        with self._lock:
            self._settings = dict(DEFAULT_SETTINGS)
            self.save()
            return dict(self._settings)


# Global singleton settings manager instance
settings_manager = SecureSettingsManager()

