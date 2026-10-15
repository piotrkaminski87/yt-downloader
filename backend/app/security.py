"""Security, Path Traversal Defense, and Integrity Verification (OWASP ASVS v4.0.3).

Standards:
- ASVS V1 & V13: Session / API Token Generation & Constant-Time Verification
- ASVS V10 & V14: Malicious Code Architecture & Binary Integrity (Anti-Planting/DLL Hijacking)
- ASVS V12: File and Resources / Strict Path Traversal Prevention
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import shutil
from pathlib import Path
from typing import Any, Optional, Sequence

from backend.app.config import get_default_download_roots

logger = logging.getLogger("yt_downloader.security")

# Reserved Windows device names (case-insensitive, with or without extensions)
WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }
)

# Characters prohibited in Windows file and directory names
INVALID_FILENAME_CHARS_REGEX = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Unicode directional formatting and control characters (e.g. RTLO \u202e, LRO \u202d, zero-width characters, BOM)
UNICODE_CONTROL_OR_BIDI_REGEX = re.compile(
    r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\u007f-\u009f]"
)


class SecurityError(Exception):
    """Base exception for all security-related failures."""


class PathTraversalError(SecurityError):
    """Raised when an attempt to escape allowed directory boundaries is detected (ASVS V12)."""


class BinaryIntegrityError(SecurityError):
    """Raised when an executable fails cryptographic hash verification (ASVS V10 & V14)."""


class TokenAuthenticationError(SecurityError):
    """Raised when session token verification fails (ASVS V1 & V13)."""


class StorageAccessError(SecurityError):
    """Raised when destination storage is unwritable or has insufficient disk space (ASVS V12.3)."""


class TamperError(SecurityError):
    """Raised when data tampering, MAC mismatch, or authentication tag verification fails (ASVS Level 2)."""


# ==============================================================================
# Token Authentication (OWASP ASVS V1 & V13)
# ==============================================================================

def generate_session_token(nbytes: int = 32) -> str:
    """Generate a cryptographically secure, URL-safe session token.

    Args:
        nbytes: Number of random bytes (32 bytes = 256 bits of entropy).

    Returns:
        URL-safe base64-encoded random token string.
    """
    return secrets.token_urlsafe(nbytes)


def verify_app_token(provided_token: Optional[str], expected_token: str) -> bool:
    """Validate a caller-supplied token using constant-time comparison.

    Protects against timing attacks on authentication tokens.

    Args:
        provided_token: The token sent in request headers or handshake.
        expected_token: The active per-session token generated at startup.

    Returns:
        True if tokens match exactly; False otherwise.
    """
    if not provided_token or not expected_token:
        return False
    return secrets.compare_digest(provided_token, expected_token)


# ==============================================================================
# Path Traversal Prevention & Allowlisting (OWASP ASVS V12)
# ==============================================================================

def sanitize_filename(filename: str, max_length: int = 255) -> str:
    """Sanitize a filename for local storage to prevent directory traversal and OS collisions.

    Rules enforced:
    - Strips leading and trailing whitespace, dots, and directory separators.
    - Replaces invalid Windows characters (<>:"/\\|?*) and control chars with underscores.
    - Rejects or prefixes Windows reserved device names (e.g. CON, PRN, AUX, NUL).
    - Truncates base filename to max_length bytes while preserving extension.

    Args:
        filename: Proposed raw filename.
        max_length: Maximum allowed filename length (default 255).

    Returns:
        Safe, sanitized filename string.

    Raises:
        PathTraversalError: If the filename contains null bytes or resolves to empty.
    """
    if "\x00" in filename:
        raise PathTraversalError("Filename contains prohibited null byte.")

    # Strip Unicode directional override / control characters (e.g. RTLO \u202e, LRO \u202d, zero-width chars)
    cleaned = UNICODE_CONTROL_OR_BIDI_REGEX.sub("", filename)

    # Remove directory separators and trim
    cleaned = cleaned.replace("\\", "_").replace("/", "_")

    # Strip directory traversal sequences (.. and consecutive dots)
    cleaned = re.sub(r"\.{2,}", "_", cleaned).strip(" ._")

    # Replace forbidden Windows characters
    cleaned = INVALID_FILENAME_CHARS_REGEX.sub("_", cleaned)

    if not cleaned:
        cleaned = "download"

    # Check for reserved Windows device names
    base_name = cleaned.split(".")[0].upper()
    if base_name in WINDOWS_RESERVED_NAMES:
        cleaned = f"safe_{cleaned}"

    # Enforce maximum length limit while preserving extension
    if len(cleaned.encode("utf-8")) > max_length:
        ext = "".join(Path(cleaned).suffixes)
        stem = cleaned[: max_length - len(ext) - 4]
        cleaned = f"{stem}{ext}"

    return cleaned


def validate_download_directory(
    target_path: Path | str,
    allowed_roots: Optional[Sequence[Path | str]] = None,
) -> Path:
    """Resolve and validate a target directory against strict allowlisted root directories.

    Guards against:
    - Path traversal attacks via `../` or `..\\` sequences
    - Alternate Data Streams (e.g. `path:stream`)
    - Network/UNC shares (`\\\\host\\share`) leading to NTLM credential leaks
    - Access to sensitive OS directories (e.g. `C:\\Windows`, `/etc`)

    Args:
        target_path: The user or request supplied directory path.
        allowed_roots: Sequence of allowed base paths. Defaults to user's
                       safe directories (Downloads, Music, Videos, Documents).

    Returns:
        Canonical absolute Path guaranteed to reside inside an allowed root.

    Raises:
        PathTraversalError: If the target path violates boundary restrictions or is invalid.
    """
    raw_str = str(target_path).strip()

    if not raw_str:
        raise PathTraversalError("Download directory path cannot be empty.")

    if "\x00" in raw_str:
        raise PathTraversalError("Path contains prohibited null byte.")

    # Detect UNC network paths on Windows (\\server\share or //server/share)
    if raw_str.startswith(("\\\\", "//")):
        raise PathTraversalError("UNC network paths are strictly prohibited to prevent credential leaks.")

    # Check for Alternate Data Streams (colon after the drive letter position)
    clean_drive_str = raw_str[2:] if len(raw_str) > 2 and raw_str[1] == ":" else raw_str
    if ":" in clean_drive_str:
        raise PathTraversalError("Alternate Data Streams (colons in path) are prohibited.")

    target = Path(raw_str)

    # Canonicalize target path (resolves symlinks, relative segments, and case)
    try:
        resolved_target = target.resolve(strict=False)
    except (OSError, RuntimeError) as err:
        raise PathTraversalError(f"Failed to resolve path: {err}") from err

    # Resolve allowed roots
    roots_to_check = (
        [Path(r).resolve() for r in allowed_roots]
        if allowed_roots is not None
        else get_default_download_roots()
    )

    if not roots_to_check:
        raise PathTraversalError("No allowed download roots configured.")

    # Verify if resolved_target is within at least one allowed root
    # Note: On Windows, paths are case-insensitive.
    is_allowed = False
    for root in roots_to_check:
        try:
            # Check relative containment
            resolved_target.relative_to(root)
            is_allowed = True
            break
        except ValueError:
            # Also handle Windows case-folding if root was resolved in different case
            if os.name == "nt":
                if str(resolved_target).lower().startswith(str(root).lower()):
                    is_allowed = True
                    break

    if not is_allowed:
        logger.warning(
            "Access denied: Target directory '%s' is not inside allowlisted roots %s",
            resolved_target,
            [str(r) for r in roots_to_check],
        )
        raise PathTraversalError(
            f"Access denied: Target directory '{resolved_target}' is outside allowed download locations."
        )

    return resolved_target


def verify_sufficient_disk_space(target_dir: Path | str, min_free_mb: int = 500) -> int:
    """Verify target directory filesystem has sufficient free disk space (OWASP ASVS V12.3).

    Args:
        target_dir: Destination folder path.
        min_free_mb: Minimum required free disk space in megabytes (default 500 MB).

    Returns:
        Available free space in megabytes.

    Raises:
        StorageAccessError: If destination directory does not exist or free space < min_free_mb.
    """
    path = Path(target_dir).resolve()
    # Check parent if target directory does not yet exist on disk
    check_dir = path
    while not check_dir.exists() and check_dir.parent != check_dir:
        check_dir = check_dir.parent

    if not check_dir.exists():
        raise StorageAccessError(f"Target storage path '{target_dir}' is unreachable.")

    try:
        usage = shutil.disk_usage(check_dir)
        free_mb = int(usage.free // (1024 * 1024))
    except Exception as exc:
        raise StorageAccessError(f"Failed querying disk space for '{check_dir}': {exc}") from exc

    if free_mb < min_free_mb:
        raise StorageAccessError(
            f"Insufficient disk space on '{check_dir}'. Available: {free_mb} MB, required: {min_free_mb} MB."
        )

    return free_mb


# ==============================================================================
# Binary Integrity Verification (OWASP ASVS V10 & V14)
# ==============================================================================

def calculate_sha256(file_path: Path | str, chunk_size: int = 65536) -> str:
    """Calculate the cryptographic SHA-256 hex digest of a file using chunked streaming.

    Args:
        file_path: Path to the target file.
        chunk_size: Streaming buffer size in bytes (default 64KB).

    Returns:
        Lowercase hexadecimal SHA-256 digest string.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the path does not point to a regular file.
    """
    path = Path(file_path).resolve()

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if not path.is_file():
        raise ValueError(f"Target is not a regular file: {path}")

    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)

    return hasher.hexdigest().lower()


def verify_binary_integrity(
    binary_path: Path | str,
    expected_sha256: str,
) -> bool:
    """Verify that an executable binary matches its expected cryptographic SHA-256 checksum.

    Mitigates Binary Planting, DLL Hijacking, and unauthorized executable tampering
    (OWASP ASVS V10 & V14).

    Args:
        binary_path: Absolute or relative path to the executable (e.g. bin/ffmpeg.exe).
        expected_sha256: Pinned hex SHA-256 string to compare against.

    Returns:
        True if the file exists and the computed hash exactly matches expected_sha256.
        False otherwise.
    """
    clean_expected = expected_sha256.strip().lower()
    if not clean_expected or len(clean_expected) != 64:
        logger.error("Invalid expected SHA-256 hash length: %d characters", len(clean_expected))
        return False

    try:
        computed_sha256 = calculate_sha256(binary_path)
    except (FileNotFoundError, ValueError, OSError) as err:
        logger.error("Binary integrity check failed for '%s': %s", binary_path, err)
        return False

    matches = secrets.compare_digest(computed_sha256, clean_expected)
    if not matches:
        logger.critical(
            "CRITICAL: Binary integrity mismatch for '%s'! Expected %s, computed %s",
            binary_path,
            clean_expected,
            computed_sha256,
        )
    return matches


def assert_binary_integrity(
    binary_path: Path | str,
    expected_sha256: str,
) -> None:
    """Verify binary integrity and raise BinaryIntegrityError if invalid.

    Args:
        binary_path: Path to the executable binary.
        expected_sha256: Pinned hex SHA-256 string.

    Raises:
        BinaryIntegrityError: If the binary is missing, modified, or corrupted.
    """
    if not verify_binary_integrity(binary_path, expected_sha256):
        raise BinaryIntegrityError(
            f"Binary integrity check failed for '{binary_path}'. File may be compromised or missing."
        )


def find_js_runtime(
    portable_dir: Optional[Path | str] = None,
) -> Optional[tuple[str, Path]]:
    """Locate a valid JavaScript runtime (Node.js, Deno, or QuickJS).

    Searches system PATH and optional portable binary directory (OWASP ASVS V10 & V14).

    Args:
        portable_dir: Optional directory containing portable binaries (e.g. project bin/).

    Returns:
        Tuple of (runtime_name, resolved_path) or None if not found.
    """
    candidates = [
        ("node", ["node", "nodejs"]),
        ("deno", ["deno"]),
        ("quickjs", ["quickjs", "qjs"]),
    ]

    # 1. Search in system PATH
    for rt_name, binary_names in candidates:
        for b_name in binary_names:
            found = shutil.which(b_name)
            if found:
                p = Path(found).resolve()
                if p.is_file():
                    return rt_name, p

    # 2. Check portable bin directory
    search_dirs: list[Path] = []
    if portable_dir:
        search_dirs.append(Path(portable_dir).resolve())

    default_bin = Path(__file__).resolve().parent.parent.parent / "bin"
    if default_bin not in search_dirs:
        search_dirs.append(default_bin)

    extensions = [".exe", ".cmd", ""] if os.name == "nt" else [""]
    for s_dir in search_dirs:
        if not s_dir.exists() or not s_dir.is_dir():
            continue
        for rt_name, binary_names in candidates:
            for b_name in binary_names:
                for ext in extensions:
                    candidate = (s_dir / f"{b_name}{ext}").resolve()
                    if candidate.is_file():
                        return rt_name, candidate

    return None


def ensure_ffmpeg_available(
    portable_dir: Optional[Path | str] = None,
) -> Optional[str]:
    """Locate or automatically provide a working FFmpeg binary (OWASP ASVS V10 & V14).

    Step A: Check system PATH (shutil.which('ffmpeg')).
    Step B: Check local project bin/ directory (bin/ffmpeg.exe).
    Step C: Fallback to imageio-ffmpeg and populate bin/ directory.

    Returns:
        String path to the FFmpeg executable or binary directory, or None if unavailable.
    """
    # Step A: Check system PATH
    ffmpeg_sys = shutil.which("ffmpeg")
    if ffmpeg_sys:
        p = Path(ffmpeg_sys).resolve()
        if p.is_file():
            return str(p)

    # Step B: Check local project bin/ directory
    bin_dir = Path(portable_dir).resolve() if portable_dir else (
        Path(__file__).resolve().parent.parent.parent / "bin"
    )
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    local_ffmpeg = bin_dir / exe_name
    if local_ffmpeg.is_file():
        return str(local_ffmpeg.resolve())

    # Step C: Auto-fallback via imageio-ffmpeg
    try:
        import imageio_ffmpeg

        ffmpeg_pkg = imageio_ffmpeg.get_ffmpeg_exe()
        if ffmpeg_pkg and Path(ffmpeg_pkg).is_file():
            try:
                bin_dir.mkdir(parents=True, exist_ok=True)
                if not local_ffmpeg.exists():
                    shutil.copyfile(ffmpeg_pkg, local_ffmpeg)
                    logger.info("Populated %s from imageio-ffmpeg fallback", local_ffmpeg)
                    return str(local_ffmpeg.resolve())
            except Exception as copy_err:
                logger.debug("Failed copying imageio-ffmpeg to bin: %s", copy_err)
            return str(Path(ffmpeg_pkg).resolve())
    except Exception as img_err:
        logger.debug("imageio-ffmpeg fallback unavailable: %s", img_err)

    return None


def resolve_organization_subdir(
    base_dir: Path | str,
    template: Any,
    uploader: Optional[str] = None,
    upload_date: Optional[str] = None,
) -> Path:
    """Safely resolve an organization subdirectory path for downloads.

    Enforces OWASP ASVS V12:
    - Normalizes template string to FolderOrganizationTemplate enum.
    - Sanitizes subfolder name components to strip path traversal sequences and reserved characters.
    - Strictly verifies that the resolved path is a subpath of base_dir (is_relative_to).
    - Raises PathTraversalError if traversal or breakout is attempted.

    Args:
        base_dir: Root output directory.
        template: FolderOrganizationTemplate enum or string ('flat', 'by_uploader', 'by_date').
        uploader: Channel / uploader name (used for BY_UPLOADER).
        upload_date: Video upload date string (used for BY_DATE).

    Returns:
        Resolved Path inside base_dir.

    Raises:
        PathTraversalError: If traversal attempt or directory escape is detected.
        SecurityError: If template name is invalid.
    """
    from backend.app.schemas import FolderOrganizationTemplate

    base_path = Path(base_dir).resolve()

    if isinstance(template, str):
        try:
            template = FolderOrganizationTemplate(template.lower().strip())
        except ValueError:
            raise SecurityError(
                f"Invalid organization template '{template}'. Allowed templates: {[t.value for t in FolderOrganizationTemplate]}"
            )

    if template == FolderOrganizationTemplate.FLAT:
        return base_path

    if template == FolderOrganizationTemplate.BY_UPLOADER:
        raw_name = uploader.strip() if (uploader and uploader.strip()) else "Unknown_Uploader"
        sanitized_name = sanitize_filename(raw_name)
        if not sanitized_name or sanitized_name == "download":
            sanitized_name = "Unknown_Uploader"
        target_dir = (base_path / sanitized_name).resolve()
    elif template == FolderOrganizationTemplate.BY_DATE:
        raw_name = upload_date.strip() if (upload_date and upload_date.strip()) else "Unknown_Date"
        sanitized_name = sanitize_filename(raw_name)
        if not sanitized_name or sanitized_name == "download":
            sanitized_name = "Unknown_Date"
        target_dir = (base_path / sanitized_name).resolve()
    else:
        raise SecurityError(f"Unsupported organization template: {template}")

    # Strict OWASP ASVS V12 relative path enforcement
    if not target_dir.is_relative_to(base_path):
        raise PathTraversalError(
            f"Directory traversal detected in organization template '{template}': "
            f"Target path '{target_dir}' escapes base directory '{base_path}'."
        )

    return target_dir


# ==============================================================================
# Local TLS/HTTPS & Secure WebSockets Certificate Generation (ASVS V14)
# ==============================================================================

def generate_self_signed_cert(
    cert_dir: Path | str,
    cert_name: str = "cert.pem",
    key_name: str = "key.pem",
    validity_days: int = 365,
) -> tuple[Path, Path]:
    """Generate local self-signed X.509 TLS certificate with loopback SAN (ASVS V14).

    Strictly binds certificate Subject Alternative Names (SAN) to:
    - IP: 127.0.0.1
    - DNS: localhost
    - IP: ::1

    Args:
        cert_dir: Directory where cert.pem and key.pem will be written.
        cert_name: Filename for the public X.509 certificate (default: cert.pem).
        key_name: Filename for the private RSA key (default: key.pem).
        validity_days: Validity duration in days (default: 365).

    Returns:
        Tuple of (cert_path, key_path).
    """
    import datetime
    import ipaddress
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    out_dir = Path(cert_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cert_path = out_dir / cert_name
    key_path = out_dir / key_name

    # If already generated and valid, reuse
    if cert_path.exists() and key_path.exists():
        try:
            cert_bytes = cert_path.read_bytes()
            existing_cert = x509.load_pem_x509_certificate(cert_bytes)
            now = datetime.datetime.now(datetime.timezone.utc)
            if existing_cert.not_valid_after_utc > now + datetime.timedelta(days=1):
                return cert_path, key_path
        except Exception as exc:
            logger.warning("Existing TLS certificate invalid or unreadable, regenerating: %s", exc)

    # Generate 2048-bit RSA private key
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "YTDownloader Desktop"),
        x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1"),
    ])

    san = x509.SubjectAlternativeName([
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.IPv6Address("::1")),
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=validity_days))
        .add_extension(san, critical=False)
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None),
            critical=True,
        )
    )
    cert = builder.sign(private_key, hashes.SHA256())

    key_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)

    # Atomic writes
    tmp_key = key_path.with_suffix(".tmp_key")
    tmp_key.write_bytes(key_bytes)
    os.replace(tmp_key, key_path)

    tmp_cert = cert_path.with_suffix(".tmp_cert")
    tmp_cert.write_bytes(cert_bytes)
    os.replace(tmp_cert, cert_path)

    if os.name != "nt":
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass

    logger.info("Generated local TLS certificate at %s and private key at %s", cert_path, key_path)
    return cert_path, key_path
