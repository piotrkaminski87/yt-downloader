"""Secure yt-dlp Self-Update Engine with Cryptographic Supply Chain Verification.

Standards & Hardening:
- OWASP ASVS v4.0.3 Level 2 (V10.3 Malicious Code & Supply Chain Integrity)
- Cryptographic Verification: Strict SHA-256 manifest verification against official SHA2-256SUMS
- Atomic Replacement: Downloads to isolated temporary file and replaces existing binary only after successful digest match
- Tamper Defense: Immediate file deletion and update abort on checksum mismatch
- Official Source Only: Enforces download strictly from official GitHub releases (yt-dlp/yt-dlp)
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import secrets
import subprocess  # nosec B404
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx
from pydantic import BaseModel, Field

from backend.app.security import BinaryIntegrityError, SecurityError

logger = logging.getLogger("yt_downloader.updater")

GITHUB_RELEASES_LATEST_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
GITHUB_ALLOWED_HOST = "github.com"
GITHUB_API_ALLOWED_HOST = "api.github.com"


class UpdateCheckResult(BaseModel):
    """Result of querying the remote release registry for newer yt-dlp versions."""
    update_available: bool = Field(..., description="True if a newer release exists remotely")
    current_version: str = Field(..., description="Active local yt-dlp version")
    latest_version: str = Field(..., description="Latest available release version tag")
    release_name: Optional[str] = Field(None, description="Release title")
    release_notes: Optional[str] = Field(None, description="Release notes summary markdown")
    published_at: Optional[str] = Field(None, description="ISO timestamp of release publication")
    binary_url: Optional[str] = Field(None, description="Direct download URL for executable asset")
    checksums_url: Optional[str] = Field(None, description="Direct download URL for SHA2-256SUMS manifest")


class UpdateRunResult(BaseModel):
    """Result of downloading, verifying, and installing the new binary."""
    success: bool
    current_version: str
    latest_version: str
    binary_path: str
    sha256: str
    message: str


def get_default_updater_bin_dir() -> Path:
    """Resolve destination directory for the yt-dlp binary."""
    env_override = os.environ.get("YT_DOWNLOADER_BIN_DIR")
    if env_override:
        path = Path(env_override).resolve()
    elif getattr(sys, "frozen", False):
        if sys.platform == "win32":
            local_app_data = os.environ.get("LOCALAPPDATA")
            base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
            path = base / "YouTubeDownloader" / "bin"
        else:
            path = Path.home() / ".local" / "share" / "YouTubeDownloader" / "bin"
    else:
        from backend.app.paths import get_bundle_dir
        path = get_bundle_dir() / "bin"

    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return path


def parse_version_tuple(v_str: str) -> Tuple[int, ...]:
    """Parse a yt-dlp version string into a comparable tuple of integers (e.g. '2025.02.19' -> (2025, 2, 19))."""
    cleaned = v_str.strip().lstrip("vV")
    parts: list[int] = []
    for part in re.split(r"[.\-_]", cleaned):
        try:
            parts.append(int(part))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def is_newer_version(latest_str: str, current_str: str) -> bool:
    """Return True if latest_str is strictly newer than current_str."""
    return parse_version_tuple(latest_str) > parse_version_tuple(current_str)


def parse_sha256sums_manifest(manifest_text: str) -> Dict[str, str]:
    """Parse SHA2-256SUMS release manifest into a filename -> sha256 lowercase mapping.

    Format per line:
        <sha256_hex> <whitespace> [*]<filename>

    Args:
        manifest_text: Raw string content of SHA2-256SUMS file.

    Returns:
        Mapping of filename (e.g. 'yt-dlp.exe') to 64-character lowercase SHA-256 hex digest.
    """
    result: Dict[str, str] = {}
    for line in manifest_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            hash_val, filename = parts
            hash_val = hash_val.strip().lower()
            clean_name = filename.strip().lstrip("*").strip()
            # Validate standard 64-character hex SHA-256 string
            if len(hash_val) == 64 and all(c in "0123456789abcdef" for c in hash_val):
                result[clean_name] = hash_val
    return result


class YtDlpUpdater:
    """Manages secure querying, supply-chain verification, and installation of yt-dlp."""

    def __init__(self, bin_dir: Optional[Path | str] = None) -> None:
        self._bin_dir = Path(bin_dir).resolve() if bin_dir else get_default_updater_bin_dir()
        self._target_binary_name = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
        self._lock = asyncio.Lock()
        self._cached_check: Optional[UpdateCheckResult] = None
        self._last_check_timestamp: float = 0.0

    @property
    def binary_path(self) -> Path:
        """Resolved filesystem path of the managed yt-dlp binary."""
        return self._bin_dir / self._target_binary_name

    def get_current_version(self) -> str:
        """Resolve current active version by checking the binary or falling back to the bundled library."""
        if self.binary_path.is_file():
            try:
                res = subprocess.run(  # nosec B603
                    [str(self.binary_path), "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip()
            except Exception as exc:
                logger.debug("Failed executing %s --version: %s", self.binary_path, exc)

        try:
            import yt_dlp.version
            return getattr(yt_dlp.version, "__version__", "2025.02.19")
        except Exception:
            return "2025.02.19"

    async def check_for_update(
        self,
        force: bool = False,
        cache_ttl_seconds: float = 300.0,
    ) -> UpdateCheckResult:
        """Query official GitHub release API asynchronously to determine if an update is available.

        Args:
            force: If True, bypass in-memory check cache.
            cache_ttl_seconds: Cache validity duration in seconds (default 5 minutes).

        Returns:
            UpdateCheckResult model.
        """
        now = time.time()
        if (
            not force
            and self._cached_check is not None
            and (now - self._last_check_timestamp) < cache_ttl_seconds
        ):
            return self._cached_check

        current_ver = self.get_current_version()

        headers = {
            "User-Agent": "YouTubeDownloader-Desktop-Updater",
            "Accept": "application/vnd.github.v3+json",
        }

        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(GITHUB_RELEASES_LATEST_URL, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        latest_tag = str(data.get("tag_name", "")).strip().lstrip("vV")
        if not latest_tag:
            raise SecurityError("GitHub release payload did not contain a valid tag_name.")

        release_name = data.get("name") or latest_tag
        release_notes = data.get("body") or ""
        published_at = data.get("published_at")

        # Discover matching binary and SHA2-256SUMS assets
        assets = data.get("assets", [])
        binary_url: Optional[str] = None
        checksums_url: Optional[str] = None

        for asset in assets:
            name = asset.get("name", "")
            dl_url = asset.get("browser_download_url", "")
            if name == self._target_binary_name:
                binary_url = dl_url
            elif name == "SHA2-256SUMS":
                checksums_url = dl_url

        update_available = is_newer_version(latest_tag, current_ver)

        result = UpdateCheckResult(
            update_available=update_available,
            current_version=current_ver,
            latest_version=latest_tag,
            release_name=release_name,
            release_notes=release_notes[:1000] if release_notes else None,
            published_at=published_at,
            binary_url=binary_url,
            checksums_url=checksums_url,
        )

        self._cached_check = result
        self._last_check_timestamp = now
        logger.info(
            "yt-dlp update check completed: current=%s, latest=%s, update_available=%s",
            current_ver,
            latest_tag,
            update_available,
        )
        return result

    async def run_update(self) -> UpdateRunResult:
        """Download latest yt-dlp binary, verify cryptographic SHA-256 against manifest, and install atomically.

        Enforces OWASP ASVS V10.3:
        1. Downloads official SHA2-256SUMS manifest and extracts pinned hash.
        2. Streams binary to isolated temporary file while calculating SHA-256 digest.
        3. Validates digest using constant-time comparison.
        4. On checksum mismatch: immediately deletes temporary file, aborts update, and raises BinaryIntegrityError.
        5. On success: atomically replaces binary in user application directory.

        Returns:
            UpdateRunResult model.

        Raises:
            BinaryIntegrityError: If cryptographic checksum verification fails.
            SecurityError: If manifest or download URL is missing or invalid.
        """
        async with self._lock:
            # 1. Fetch latest release metadata
            check_result = await self.check_for_update(force=True)

            if not check_result.binary_url:
                raise SecurityError(
                    f"Asset '{self._target_binary_name}' was not found in release {check_result.latest_version}."
                )

            if not check_result.checksums_url:
                raise SecurityError(
                    f"Official checksums manifest 'SHA2-256SUMS' was not found in release {check_result.latest_version}."
                )

            headers = {
                "User-Agent": "YouTubeDownloader-Desktop-Updater",
            }

            self._bin_dir.mkdir(parents=True, exist_ok=True)
            tmp_binary_path = self._bin_dir / f"{self._target_binary_name}.tmp_{int(time.time())}"

            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                # 2. Download and parse official SHA2-256SUMS manifest
                logger.info("Downloading official SHA2-256SUMS manifest from %s", check_result.checksums_url)
                manifest_resp = await client.get(check_result.checksums_url, headers=headers)
                manifest_resp.raise_for_status()

                manifest = parse_sha256sums_manifest(manifest_resp.text)
                expected_sha256 = manifest.get(self._target_binary_name)
                if not expected_sha256:
                    raise SecurityError(
                        f"Target asset '{self._target_binary_name}' is not listed in official SHA2-256SUMS manifest."
                    )

                logger.info("Pinned expected SHA-256 for %s: %s", self._target_binary_name, expected_sha256)

                # 3. Stream binary download to temporary file and compute SHA-256 in real time
                hasher = hashlib.sha256()
                logger.info("Streaming binary download from %s...", check_result.binary_url)

                try:
                    async with client.stream("GET", check_result.binary_url, headers=headers) as stream:
                        stream.raise_for_status()
                        with open(tmp_binary_path, "wb") as f:
                            async for chunk in stream.aiter_bytes(chunk_size=65536):
                                if chunk:
                                    f.write(chunk)
                                    hasher.update(chunk)
                except Exception as exc:
                    if tmp_binary_path.exists():
                        tmp_binary_path.unlink(missing_ok=True)
                    raise SecurityError(f"Failed downloading update binary: {exc}") from exc

            # 4. Strict Cryptographic Integrity Check (OWASP ASVS V10.3)
            computed_sha256 = hasher.hexdigest().lower()

            if not secrets.compare_digest(computed_sha256, expected_sha256):
                # Checksum mismatch: immediately delete untrusted file and abort
                if tmp_binary_path.exists():
                    tmp_binary_path.unlink(missing_ok=True)
                logger.critical(
                    "SUPPLY CHAIN TAMPERING DETECTED: Binary SHA-256 digest %s did not match expected %s!",
                    computed_sha256,
                    expected_sha256,
                )
                raise BinaryIntegrityError(
                    f"Cryptographic integrity check failed! Expected {expected_sha256}, computed {computed_sha256}. Update aborted."
                )

            logger.info("Cryptographic supply chain verification PASSED (SHA-256: %s)", computed_sha256)

            # 5. Atomic installation
            os.replace(tmp_binary_path, self.binary_path)

            if sys.platform != "win32":
                try:
                    os.chmod(self.binary_path, 0o755)  # nosec B103
                except OSError:
                    pass

            # Update cache
            self._cached_check = UpdateCheckResult(
                update_available=False,
                current_version=check_result.latest_version,
                latest_version=check_result.latest_version,
                release_name=check_result.release_name,
                release_notes=check_result.release_notes,
                published_at=check_result.published_at,
                binary_url=check_result.binary_url,
                checksums_url=check_result.checksums_url,
            )

            msg = f"Successfully updated yt-dlp to version {check_result.latest_version} with verified SHA-256 digest."
            logger.info(msg)

            return UpdateRunResult(
                success=True,
                current_version=check_result.latest_version,
                latest_version=check_result.latest_version,
                binary_path=str(self.binary_path),
                sha256=computed_sha256,
                message=msg,
            )


# Global singleton updater instance
updater = YtDlpUpdater()
