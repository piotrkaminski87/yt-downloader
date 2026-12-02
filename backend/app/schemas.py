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

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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

# Regex for validated HH:MM:SS or MM:SS timestamp format
TIMESTAMP_REGEX = re.compile(r"^(?:(\d{1,2}):)?([0-5]\d):([0-5]\d)$")


def validate_optional_timestamp(value: Optional[str]) -> Optional[str]:
    """Validate optional HH:MM:SS or MM:SS timestamp strings."""
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if not TIMESTAMP_REGEX.match(clean):
        raise ValueError(f"Invalid timestamp format '{value}'. Expected HH:MM:SS or MM:SS.")
    return clean


def parse_timestamp_to_seconds(value: str) -> float:
    """Convert validated HH:MM:SS or MM:SS string into total seconds."""
    clean = value.strip()
    match = TIMESTAMP_REGEX.match(clean)
    if not match:
        raise ValueError(f"Invalid timestamp format '{value}'. Expected HH:MM:SS or MM:SS.")
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    return float(hours * 3600 + minutes * 60 + seconds)


class TaskStatus(str, Enum):
    """Lifecycle states of a download task."""
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPRESSING_MP3 = "compressing_mp3"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"
    PAUSED = "paused"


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
    """MP3 compression bitrates in kbps or VBR quality presets."""
    B128 = "128"
    B192 = "192"
    B320 = "320"
    V0 = "V0"
    V2 = "V2"


class FolderOrganizationTemplate(str, Enum):
    """Output subfolder organization template types."""
    FLAT = "flat"
    BY_UPLOADER = "by_uploader"
    BY_DATE = "by_date"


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
    embed_metadata: bool = Field(
        default=False,
        description="Embed ID3v2 tags and cover art thumbnail into output MP3 file",
    )
    normalize_audio: bool = Field(
        default=False,
        description="Apply EBU R128 loudness normalization filter to audio stream",
    )
    remove_sponsors: bool = Field(
        default=False,
        description="Filter and remove sponsor, intro, and outro segments using SponsorBlock",
    )
    split_chapters: bool = Field(
        default=False,
        description="Split multi-chapter videos into separate numbered tracks inside a subfolder",
    )
    embed_chapters: bool = Field(
        default=True,
        description="Embed chapter markers into media file metadata when not splitting",
    )
    start_time: Optional[str] = Field(
        default=None,
        description="Optional section trim start time in HH:MM:SS or MM:SS format",
    )
    end_time: Optional[str] = Field(
        default=None,
        description="Optional section trim end time in HH:MM:SS or MM:SS format",
    )
    folder_template: FolderOrganizationTemplate = Field(
        default=FolderOrganizationTemplate.FLAT,
        description="Subfolder organization template (flat, by_uploader, by_date)",
    )
    rate_limit_kbps: Optional[int] = Field(
        default=None,
        ge=0,
        description="Bandwidth download limit in KB/s (None for unlimited)",
    )

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def check_timestamp_format(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return validate_optional_timestamp(str(v))

    @model_validator(mode="after")
    def validate_time_range(self) -> "CreateDownloadTaskRequest":
        if self.start_time and self.end_time:
            if parse_timestamp_to_seconds(self.start_time) >= parse_timestamp_to_seconds(self.end_time):
                raise ValueError("start_time must be strictly earlier than end_time.")
        return self

    @field_validator("audio_bitrate", mode="before")
    @classmethod
    def normalize_audio_bitrate(cls, v: Any) -> Any:
        if isinstance(v, str) and v.upper() in {"V0", "V2"}:
            return v.upper()
        return v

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
    file_path: Optional[str] = None
    target_dir: Optional[str] = None
    embed_metadata: bool = True
    normalize_audio: bool = False
    remove_sponsors: bool = False
    split_chapters: bool = False
    embed_chapters: bool = True
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    folder_template: FolderOrganizationTemplate = FolderOrganizationTemplate.FLAT
    rate_limit_kbps: Optional[int] = None
    created_at: float
    updated_at: float

    @model_validator(mode="after")
    def sync_output_and_file_path(self) -> "TaskProgress":
        if self.output_path and not self.file_path:
            self.file_path = self.output_path
        elif self.file_path and not self.output_path:
            self.output_path = self.file_path
        return self


class GlobalProgress(BaseModel):
    """Aggregated global progress metrics across all tasks in current session/batch."""

    model_config = ConfigDict(str_strip_whitespace=True)

    total_files: int = 0
    completed_files: int = 0
    failed_files: int = 0
    active_files: int = 0
    queued_files: int = 0
    overall_progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    total_speed_bps: float = 0.0
    overall_eta_seconds: Optional[int] = None


class SanitizeUrlsRequest(BaseModel):
    """Payload to clean and extract YouTube links from messy freeform text."""
    raw_text: str = Field(..., description="Arbitrary text containing one or more YouTube URLs")


class SanitizedUrlItem(BaseModel):
    """Details of a single sanitized YouTube URL including duplicate history match."""
    url: str
    video_id: str
    already_downloaded: bool = False


class SanitizeUrlsResponse(BaseModel):
    """Result of bulk URL extraction and sanitization."""
    valid_urls: List[str]
    discarded_count: int
    items: List[SanitizedUrlItem] = Field(default_factory=list)
    already_downloaded_count: int = 0
    already_downloaded_urls: List[str] = Field(default_factory=list)


class BatchCreateTasksRequest(BaseModel):
    """Payload to sanitize raw text and enqueue all extracted YouTube links in batch."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    raw_text: str = Field(..., description="Raw multiline text or list containing YouTube URLs")
    mode: DownloadMode = Field(default=DownloadMode.MP3, description="Target format (mp3 or video)")
    quality: Optional[str] = Field(
        default=None,
        description="Quality setting: video resolution ('720p', '1080p', 'best') or MP3 bitrate ('128', '192', '320', 'V0', 'V2')",
    )
    output_dir: Optional[str] = Field(
        default=None,
        description="Target download directory path",
    )
    embed_metadata: bool = Field(
        default=False,
        description="Embed ID3v2 tags and cover art thumbnail into output MP3 file",
    )
    normalize_audio: bool = Field(
        default=False,
        description="Apply EBU R128 loudness normalization filter to audio stream",
    )
    remove_sponsors: bool = Field(
        default=False,
        description="Filter and remove sponsor, intro, and outro segments using SponsorBlock",
    )
    split_chapters: bool = Field(
        default=False,
        description="Split multi-chapter videos into separate numbered tracks inside a subfolder",
    )
    embed_chapters: bool = Field(
        default=True,
        description="Embed chapter markers into media file metadata when not splitting",
    )
    start_time: Optional[str] = Field(
        default=None,
        description="Optional section trim start time in HH:MM:SS or MM:SS format",
    )
    end_time: Optional[str] = Field(
        default=None,
        description="Optional section trim end time in HH:MM:SS or MM:SS format",
    )
    folder_template: FolderOrganizationTemplate = Field(
        default=FolderOrganizationTemplate.FLAT,
        description="Subfolder organization template (flat, by_uploader, by_date)",
    )
    rate_limit_kbps: Optional[int] = Field(
        default=None,
        ge=0,
        description="Bandwidth download limit in KB/s (None for unlimited)",
    )

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def check_timestamp_format(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return validate_optional_timestamp(str(v))

    @model_validator(mode="after")
    def validate_time_range(self) -> "BatchCreateTasksRequest":
        if self.start_time and self.end_time:
            if parse_timestamp_to_seconds(self.start_time) >= parse_timestamp_to_seconds(self.end_time):
                raise ValueError("start_time must be strictly earlier than end_time.")
        return self


class BandwidthLimitRequest(BaseModel):
    """Payload to adjust runtime global download bandwidth throttling."""
    rate_limit_kbps: Optional[int] = Field(
        default=None,
        ge=0,
        description="Global bandwidth throttling cap in KB/s. Set to None or 0 for unlimited.",
    )


class BandwidthLimitResponse(BaseModel):
    """Response containing active bandwidth throttling configuration."""
    rate_limit_kbps: Optional[int] = None
    status: str = "ok"


class BatchCreateTasksResponse(BaseModel):
    """Summary of batch task creation."""
    enqueued_count: int
    discarded_count: int
    tasks: List[TaskProgress]
    global_progress: GlobalProgress


class TaskListResponse(BaseModel):
    """Response containing list of active and completed tasks along with global progress."""
    tasks: List[TaskProgress]
    global_progress: Optional[GlobalProgress] = None


class TaskCancelResponse(BaseModel):
    """Response payload for task cancellation request."""
    task_id: str
    cancelled: bool
    message: str


class WebSocketProgressMessage(BaseModel):
    """Message payload sent over WebSocket stream for progress updates."""
    event: Literal["task_update", "task_completed", "task_error", "task_cancelled", "snapshot"]
    task: Optional[TaskProgress] = None
    tasks: Optional[List[TaskProgress]] = None
    global_progress: Optional[GlobalProgress] = None


class PreviewUrlRequest(BaseModel):
    """Payload to preview metadata for a single YouTube URL."""
    model_config = ConfigDict(str_strip_whitespace=True)
    url: str = Field(..., description="Target YouTube URL to inspect")


class EngineStatusResponse(BaseModel):
    """Health and release version status of the underlying yt-dlp engine."""
    current_version: str
    latest_version: Optional[str] = None
    status: str = "up_to_date"  # "up_to_date" | "update_available"
    release_name: Optional[str] = None
    published_at: Optional[str] = None


class BatchPreviewRequest(BaseModel):
    """Payload to preview metadata for a batch of YouTube URLs without downloading."""
    model_config = ConfigDict(str_strip_whitespace=True)
    raw_text: str = Field(..., description="Raw text containing candidate YouTube URLs")


class PreviewItem(BaseModel):
    """Metadata preview of a single YouTube video or playlist item."""
    url: str
    title: str
    duration_seconds: Optional[int] = None
    thumbnail: Optional[str] = None
    channel: Optional[str] = None


class BatchPreviewResponse(BaseModel):
    """Summary of batch preview extraction."""
    items: List[PreviewItem]
    total_items: int
    discarded_count: int


class DiskSpaceResponse(BaseModel):
    """Filesystem storage metrics for a given target directory."""
    path: str
    free_bytes: int
    free_mb: int
    total_mb: int
    percent_free: float


class AppSettings(BaseModel):
    """User preferences and security settings model (OWASP ASVS V6 & V8)."""
    proxy_url: Optional[str] = Field(
        default=None,
        description="Optional proxy URL (http://, https://, socks5://) for routing requests",
    )
    default_download_dir: Optional[str] = Field(
        default=None,
        description="Default download destination directory",
    )
    folder_template: FolderOrganizationTemplate = Field(
        default=FolderOrganizationTemplate.FLAT,
        description="Default subfolder organization template",
    )
    default_mode: DownloadMode = Field(
        default=DownloadMode.MP3,
        description="Default download mode ('mp3' or 'video')",
    )
    default_format: Optional[str] = Field(
        default=None,
        description="Alias for default format ('mp3' or 'video'/'mp4')",
    )
    default_audio_bitrate: AudioBitrate = Field(
        default=AudioBitrate.B320,
        description="Default MP3 bitrate or VBR preset",
    )
    default_video_quality: VideoQuality = Field(
        default=VideoQuality.P1080,
        description="Default video quality",
    )
    embed_metadata: bool = Field(
        default=True,
        description="Whether to embed ID3v2 metadata & thumbnail cover art",
    )
    normalize_audio: bool = Field(
        default=False,
        description="Whether to normalize audio volume (EBU R128)",
    )
    remove_sponsors: bool = Field(
        default=False,
        description="Whether to strip sponsors via SponsorBlock",
    )
    split_chapters: bool = Field(
        default=False,
        description="Whether to split chapters into separate tracks",
    )
    rate_limit_kbps: Optional[int] = Field(
        default=None,
        ge=0,
        description="Default global bandwidth limit in KB/s (None for unlimited)",
    )
    minimize_to_tray: bool = Field(
        default=True,
        description="Whether to minimize to system tray instead of closing",
    )
    enable_clipboard_monitor: bool = Field(
        default=True,
        description="Whether to monitor clipboard for YouTube URLs",
    )
    max_concurrent_downloads: int = Field(
        default=2,
        ge=1,
        le=5,
        description="Maximum concurrent active downloads (1 to 5)",
    )
    post_queue_action: str = Field(
        default="none",
        description="Action to take when download queue finishes (none, quit, sleep, shutdown)",
    )
    status: Optional[str] = Field(
        default="ok",
        description="Status indicator",
    )
    settings: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Nested application settings object",
    )

    @field_validator("default_mode", mode="before")
    @classmethod
    def normalize_mode(cls, v: Any) -> Any:
        if v is None:
            return DownloadMode.MP3
        raw = getattr(v, "value", v)
        v_clean = str(raw).lower().strip()
        if "video" in v_clean or "mp4" in v_clean:
            return DownloadMode.VIDEO
        if "mp3" in v_clean or "audio" in v_clean:
            return DownloadMode.MP3
        return v

    @field_validator("proxy_url")
    @classmethod
    def validate_proxy(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        parsed = urllib.parse.urlsplit(cleaned)
        if parsed.scheme.lower() not in {"http", "https", "socks4", "socks5", "socks5h"}:
            raise ValueError(f"Invalid proxy scheme '{parsed.scheme}'. Must be http, https, or socks5.")
        return cleaned


class UpdateAppSettingsRequest(BaseModel):
    """Payload to update application settings (OWASP ASVS V6 & V8)."""
    proxy_url: Optional[str] = None
    default_download_dir: Optional[str] = None
    folder_template: Optional[FolderOrganizationTemplate] = None
    default_mode: Optional[DownloadMode] = None
    default_format: Optional[str] = None
    default_audio_bitrate: Optional[AudioBitrate] = None
    default_video_quality: Optional[VideoQuality] = None
    embed_metadata: Optional[bool] = None
    normalize_audio: Optional[bool] = None
    remove_sponsors: Optional[bool] = None
    split_chapters: Optional[bool] = None
    rate_limit_kbps: Optional[int] = None
    minimize_to_tray: Optional[bool] = None
    enable_clipboard_monitor: Optional[bool] = None
    max_concurrent_downloads: Optional[int] = Field(default=None, ge=1, le=5)
    post_queue_action: Optional[str] = None

    @field_validator("default_mode", mode="before")
    @classmethod
    def normalize_mode(cls, v: Any) -> Any:
        if v is None:
            return None
        raw = getattr(v, "value", v)
        v_clean = str(raw).lower().strip()
        if "video" in v_clean or "mp4" in v_clean:
            return DownloadMode.VIDEO
        if "mp3" in v_clean or "audio" in v_clean:
            return DownloadMode.MP3
        return v

    @field_validator("proxy_url")
    @classmethod
    def validate_proxy(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return ""
        parsed = urllib.parse.urlsplit(cleaned)
        if parsed.scheme.lower() not in {"http", "https", "socks4", "socks5", "socks5h"}:
            raise ValueError(f"Invalid proxy scheme '{parsed.scheme}'. Must be http, https, or socks5.")
        return cleaned


class PowerActionRequest(BaseModel):
    """Payload to configure or trigger a post-queue power action."""
    action: str = Field(default="none", description="Action name: none, quit, sleep, shutdown")


class PowerActionResponse(BaseModel):
    """Response containing active post-queue power action."""
    action: str = "none"
    status: str = "ok"


class CheckDuplicateRequest(BaseModel):
    """Payload to check for duplicate YouTube downloads."""
    url: str = Field(..., description="YouTube URL or 11-char video ID to check against download history")


class HistoryRecordItem(BaseModel):
    """Single history record entry."""
    id: int
    video_id: str
    url: Optional[str] = None
    title: Optional[str] = None
    format: Optional[str] = None
    quality: Optional[str] = None
    file_path: Optional[str] = None
    file_size: Optional[int] = None
    downloaded_at: Optional[str] = None
    file_exists: bool = False


class CheckDuplicateResponse(BaseModel):
    """Result of checking a URL/ID against history database."""
    is_duplicate: bool
    video_id: Optional[str] = None
    existing: Optional[HistoryRecordItem] = None




