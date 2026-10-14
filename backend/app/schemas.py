"""Pydantic v2 schemas and strict input validation models (OWASP ASVS V5 & V12).

Defends against:
- SSRF (Server-Side Request Forgery) attacks by strictly allowlisting YouTube HTTPS domains.
- Protocol smuggling by rejecting non-HTTPS schemes (e.g. file://, gopher://, http://).
- Loopback and private IP SSRF pivots via yt-dlp URL parsing.
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


# Strictly allowlisted YouTube domains
ALLOWED_YOUTUBE_DOMAINS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
})

# Regex to validate standard YouTube video ID format (11 characters)
YOUTUBE_VIDEO_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]{11}$")


class TaskStatus(str, Enum):
    """Lifecycle states of a download task."""
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPRESSING_MP3 = "compressing_mp3"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"


class DownloadMode(str, Enum):
    """Download output format modes."""
    VIDEO = "video"
    MP3 = "mp3"


class VideoQuality(str, Enum):
    """Video download resolution presets."""
    P720 = "720p"
    P1080 = "1080p"
    BEST = "best"


class AudioBitrate(str, Enum):
    """MP3 compression bitrates in kbps."""
    B128 = "128"
    B192 = "192"
    B320 = "320"


def validate_youtube_url(raw_url: str) -> str:
    """Validate that raw_url is strictly an HTTPS YouTube URL.

    Mitigates ASVS V5 SSRF risks:
    - Scheme MUST be 'https'.
    - Hostname MUST match explicit YouTube domains (case-insensitive).
    - Blocks all IP addresses (IPv4, IPv6, hex/octal representations).
    - Prohibits username/password authentication in authority (e.g. https://user:pass@evil.com).
    - Verifies URL structure contains valid path/query.

    Args:
        raw_url: Candidate URL string.

    Returns:
        Clean, validated HTTPS URL string.

    Raises:
        ValueError: If validation fails.
    """
    clean = raw_url.strip()
    if not clean:
        raise ValueError("URL cannot be empty.")

    try:
        parsed = urllib.parse.urlsplit(clean)
    except Exception as err:
        raise ValueError(f"Invalid URL structure: {err}") from err

    # 1. Scheme enforcement: strictly HTTPS
    if parsed.scheme.lower() != "https":
        raise ValueError(
            f"Prohibited URL scheme '{parsed.scheme}'. Only 'https://' is allowed to prevent SSRF."
        )

    # 2. Block userinfo (@ in authority)
    if "@" in parsed.netloc:
        raise ValueError("URL cannot contain userinfo credentials (@ symbol).")

    # 3. Extract hostname (strip optional port)
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("URL missing valid hostname.")

    # 4. Strictly block numeric IP addresses (IPv4 / IPv6 / loopback / private)
    try:
        ipaddress.ip_address(hostname)
        raise ValueError("Direct IP address URLs are strictly prohibited to prevent SSRF.")
    except ValueError as ip_err:
        if "Direct IP address" in str(ip_err):
            raise
        # Expected: hostname is not an IP address

    # 5. Domain Allowlisting
    if hostname not in ALLOWED_YOUTUBE_DOMAINS:
        raise ValueError(
            f"Prohibited domain '{hostname}'. Allowed domains: {sorted(ALLOWED_YOUTUBE_DOMAINS)}"
        )

    # 6. Basic path structure sanity check
    path = parsed.path
    if hostname == "youtu.be":
        # youtu.be/<video_id>
        video_id = path.lstrip("/")
        if not video_id:
            raise ValueError("youtu.be URL missing video ID in path.")
    else:
        # youtube.com/watch?v=... or /shorts/... or /v/... or /embed/...
        is_watch = path.startswith("/watch")
        is_shorts = path.startswith("/shorts/")
        is_embed = path.startswith("/embed/")
        is_v = path.startswith("/v/")
        is_playlist = path.startswith("/playlist")
        if not (is_watch or is_shorts or is_embed or is_v or is_playlist):
            raise ValueError(
                "YouTube URL must point to a video watch, shorts, embed, or playlist path."
            )

    return clean


class CreateDownloadTaskRequest(BaseModel):
    """Payload to enqueue a new YouTube download task."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    url: str = Field(..., description="HTTPS YouTube URL to download")
    mode: DownloadMode = Field(default=DownloadMode.MP3, description="Target format (mp3 or video)")
    video_quality: VideoQuality = Field(
        default=VideoQuality.P1080,
        description="Resolution limit for video mode (720p, 1080p, best)",
    )
    audio_bitrate: AudioBitrate = Field(
        default=AudioBitrate.B320,
        description="MP3 CBR bitrate in kbps (128, 192, 320)",
    )
    target_dir: Optional[str] = Field(
        default=None,
        description="Target directory path for output file. Validated against allowlisted roots.",
    )
    noplaylist: bool = Field(
        default=True,
        description="If True, download only the single video if URL contains a playlist parameter.",
    )

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        """Validate URL against SSRF and scheme restrictions."""
        return validate_youtube_url(v)


class TaskProgress(BaseModel):
    """Real-time progress and status representation of a single download job."""

    model_config = ConfigDict(str_strip_whitespace=True)

    task_id: str = Field(default_factory=lambda: str(uuid4()))
    url: str
    mode: DownloadMode
    video_quality: VideoQuality = VideoQuality.P1080
    audio_bitrate: AudioBitrate = AudioBitrate.B320
    status: TaskStatus = TaskStatus.QUEUED
    title: Optional[str] = None
    thumbnail: Optional[str] = None
    format_label: Optional[str] = None
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    downloaded_bytes: int = 0
    total_bytes: Optional[int] = None
    speed_bps: Optional[float] = None
    eta_seconds: Optional[int] = None
    error_message: Optional[str] = None
    output_path: Optional[str] = None
    created_at: float
    updated_at: float


class TaskListResponse(BaseModel):
    """Response containing list of active and completed tasks."""
    tasks: List[TaskProgress]


class TaskCancelResponse(BaseModel):
    """Response payload for task cancellation request."""
    task_id: str
    cancelled: bool
    message: str


class WebSocketProgressMessage(BaseModel):
    """Message payload sent over WebSocket stream for progress updates."""
    event: Literal["task_update", "task_completed", "task_error", "task_cancelled"]
    task: TaskProgress
