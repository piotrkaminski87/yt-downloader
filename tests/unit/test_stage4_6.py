"""Unit tests for Stage 4.6 Advanced Workflow enhancements.

Covers:
- Safe output organization templates (FLAT, BY_UPLOADER, BY_DATE) & Path Traversal defense (OWASP ASVS V12)
- Local SQLite download history registry & duplicate detection
- Dynamic bandwidth throttling & rate limit configuration (PATCH /api/settings/bandwidth)
- Chapter splitting (FFmpegSplitChapters) and outtmpl mapping
- MP3 Variable Bitrate (VBR V0, V2) compression settings
"""

from __future__ import annotations

import collections
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.downloader import TaskManager
from backend.app.history import DownloadHistoryManager, compute_file_sha256
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    FolderOrganizationTemplate,
    VideoQuality,
)
from backend.app.security import (
    PathTraversalError,
    SecurityError,
    generate_session_token,
    resolve_organization_subdir,
)
from backend.app.server import create_app


class TestSafeFolderTemplates:
    """OWASP ASVS V12: Safe output folder organization and path traversal defense."""

    def test_resolve_flat_template(self, tmp_path: Path) -> None:
        """FLAT template returns the base directory unchanged."""
        result = resolve_organization_subdir(tmp_path, FolderOrganizationTemplate.FLAT)
        assert result == tmp_path.resolve()

    def test_resolve_by_uploader(self, tmp_path: Path) -> None:
        """BY_UPLOADER template returns a sanitized child subdirectory."""
        result = resolve_organization_subdir(
            tmp_path,
            FolderOrganizationTemplate.BY_UPLOADER,
            uploader="Rick Astley Official",
        )
        assert result == (tmp_path / "Rick Astley Official").resolve()
        assert result.is_relative_to(tmp_path.resolve())

    def test_resolve_by_uploader_empty_fallback(self, tmp_path: Path) -> None:
        """Empty or whitespace uploader name falls back safely to 'Unknown_Uploader'."""
        result = resolve_organization_subdir(
            tmp_path,
            FolderOrganizationTemplate.BY_UPLOADER,
            uploader="   ",
        )
        assert result == (tmp_path / "Unknown_Uploader").resolve()
        assert result.is_relative_to(tmp_path.resolve())

    def test_resolve_by_date(self, tmp_path: Path) -> None:
        """BY_DATE template returns a sanitized child directory."""
        result = resolve_organization_subdir(
            tmp_path,
            FolderOrganizationTemplate.BY_DATE,
            upload_date="2026-10",
        )
        assert result == (tmp_path / "2026-10").resolve()
        assert result.is_relative_to(tmp_path.resolve())

    def test_resolve_traversal_attack_prevented(self, tmp_path: Path) -> None:
        """Path traversal sequences (../..) in uploader or date must be neutralized or rejected."""
        malicious_uploader = r"..\..\Windows\System32"
        result = resolve_organization_subdir(
            tmp_path,
            FolderOrganizationTemplate.BY_UPLOADER,
            uploader=malicious_uploader,
        )
        # Slashes and traversal sequences stripped; path strictly confined inside tmp_path
        assert result.is_relative_to(tmp_path.resolve())
        assert ".." not in str(result)
        assert "System32" in str(result)

    def test_invalid_template_name_raises(self, tmp_path: Path) -> None:
        """Invalid template names raise SecurityError."""
        with pytest.raises(SecurityError) as exc_info:
            resolve_organization_subdir(tmp_path, "invalid_template_mode")
        assert "Invalid organization template" in str(exc_info.value)


class TestDownloadHistoryAndDuplicateDetection:
    """Download History registry and duplicate detection tests."""

    def test_history_record_and_query(self, tmp_path: Path) -> None:
        """Record downloads and query history with is_downloaded and get_record."""
        db_file = tmp_path / "test_history.db"
        hist = DownloadHistoryManager(db_path=db_file)

        assert hist.is_downloaded("dQw4w9WgXcQ") is False

        # Record a download
        dummy_file = tmp_path / "never_gonna.mp3"
        dummy_file.write_text("audio content bytes", encoding="utf-8")

        rec = hist.record_download(
            video_id="dQw4w9WgXcQ",
            mode="mp3",
            file_path=str(dummy_file),
            title="Never Gonna Give You Up",
        )

        assert rec["video_id"] == "dQw4w9WgXcQ"
        assert rec["sha256_hash"] is not None
        assert hist.is_downloaded("dQw4w9WgXcQ") is True
        assert hist.is_downloaded("dQw4w9WgXcQ", mode="mp3") is True
        assert hist.is_downloaded("dQw4w9WgXcQ", mode="video") is False

        fetched = hist.get_record("dQw4w9WgXcQ")
        assert fetched is not None
        assert fetched["title"] == "Never Gonna Give You Up"

    def test_history_clear_and_delete(self, tmp_path: Path) -> None:
        """Verify delete_record and clear_history operations."""
        db_file = tmp_path / "test_history.db"
        hist = DownloadHistoryManager(db_path=db_file)

        hist.record_download(video_id="video111111", mode="mp3", file_path="song1.mp3")
        hist.record_download(video_id="video222222", mode="video", file_path="video2.mp4")

        assert len(hist.get_history()) == 2
        assert hist.delete_record("video111111") is True
        assert len(hist.get_history()) == 1

        hist.clear_history()
        assert len(hist.get_history()) == 0

    def test_compute_file_sha256_accuracy(self, tmp_path: Path) -> None:
        """SHA-256 calculation matches expected digest."""
        test_file = tmp_path / "test.bin"
        test_file.write_bytes(b"deterministic content for sha256")

        computed = compute_file_sha256(test_file)
        import hashlib
        expected = hashlib.sha256(b"deterministic content for sha256").hexdigest()
        assert computed == expected

        assert compute_file_sha256(tmp_path / "non_existent.bin") is None


class TestBandwidthLimiterAndEndpoints:
    """Dynamic Bandwidth throttling and REST endpoints."""

    @pytest.fixture
    def token(self) -> str:
        return generate_session_token(32)

    @pytest.fixture
    def test_app(self, token: str, tmp_path: Path):
        cfg = Settings(
            APP_NAME="Stage 4.6 Test App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        app = create_app(session_token=token, app_settings=cfg, allowed_download_roots=[tmp_path])
        return app

    def test_patch_and_get_bandwidth_limit(self, test_app, token: str) -> None:
        """PATCH and GET /api/settings/bandwidth updates and retrieves runtime speed cap."""
        client = TestClient(test_app)

        # Set limit to 5 MB/s (5120 KB/s)
        resp = client.patch(
            "/api/settings/bandwidth",
            json={"rate_limit_kbps": 5120},
            headers={"X-App-Token": token},
        )
        assert resp.status_code == 200
        assert resp.json()["rate_limit_kbps"] == 5120

        # Query limit
        resp_get = client.get("/api/settings/bandwidth", headers={"X-App-Token": token})
        assert resp_get.status_code == 200
        assert resp_get.json()["rate_limit_kbps"] == 5120

        # Reset to unlimited
        resp_reset = client.patch(
            "/api/settings/bandwidth",
            json={"rate_limit_kbps": None},
            headers={"X-App-Token": token},
        )
        assert resp_reset.status_code == 200
        assert resp_reset.json()["rate_limit_kbps"] is None

    def test_bandwidth_limit_in_ydl_options(self, tmp_path: Path) -> None:
        """Bandwidth rate limit in request maps to yt-dlp 'ratelimit' (bytes/sec)."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            rate_limit_kbps=2048,  # 2 MB/s
        )
        opts = mgr._build_ydl_options(
            task_id="bw-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )
        assert opts["ratelimit"] == 2048 * 1024
        mgr.shutdown()

    def test_sanitize_urls_flags_duplicate_from_history(self, test_app, token: str) -> None:
        """POST /api/sanitize-urls flags already_downloaded=True for videos in history."""
        from backend.app.history import history_manager

        # Pre-populate history
        history_manager.record_download(
            video_id="dQw4w9WgXcQ",
            mode="mp3",
            file_path="dummy.mp3",
        )

        client = TestClient(test_app)
        resp = client.post(
            "/api/sanitize-urls",
            json={
                "raw_text": (
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
                    "https://www.youtube.com/watch?v=jNQXAC9IVRw"
                )
            },
            headers={"X-App-Token": token},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["discarded_count"] == 0
        assert len(data["items"]) == 2

        rick_roll = next(i for i in data["items"] if i["video_id"] == "dQw4w9WgXcQ")
        assert rick_roll["already_downloaded"] is True

        other_video = next(i for i in data["items"] if i["video_id"] == "jNQXAC9IVRw")
        assert other_video["already_downloaded"] is False

        assert data["already_downloaded_count"] == 1
        assert "https://www.youtube.com/watch?v=dQw4w9WgXcQ" in data["already_downloaded_urls"]

        # Clean up history entry
        history_manager.delete_record("dQw4w9WgXcQ")


class TestChapterSplittingAndVBR:
    """Chapter splitting (FFmpegSplitChapters) and Variable Bitrate (VBR) compression."""

    def test_vbr_mp3_options(self, tmp_path: Path) -> None:
        """VBR V0 and V2 must configure LAME -q:a 0 and -q:a 2."""
        mgr = TaskManager(max_concurrent_downloads=1)

        # Test V0
        req_v0 = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            audio_bitrate=AudioBitrate.V0,
        )
        opts_v0 = mgr._build_ydl_options(
            task_id="v0-test",
            request=req_v0,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )
        assert opts_v0["postprocessors"][0]["preferredquality"] == "0"
        extract_args_v0 = opts_v0["postprocessor_args"]["ExtractAudio"]
        assert "-q:a" in extract_args_v0
        assert "0" in extract_args_v0

        # Test V2
        req_v2 = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            audio_bitrate=AudioBitrate.V2,
        )
        opts_v2 = mgr._build_ydl_options(
            task_id="v2-test",
            request=req_v2,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )
        assert opts_v2["postprocessors"][0]["preferredquality"] == "2"
        extract_args_v2 = opts_v2["postprocessor_args"]["ExtractAudio"]
        assert "-q:a" in extract_args_v2
        assert "2" in extract_args_v2

        mgr.shutdown()

    def test_chapter_splitting_mp3_and_video(self, tmp_path: Path) -> None:
        """split_chapters=True adds FFmpegSplitChapters and chapter outtmpl."""
        mgr = TaskManager(max_concurrent_downloads=1)

        req_mp3 = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            split_chapters=True,
        )
        opts_mp3 = mgr._build_ydl_options(
            task_id="chapter-mp3-test",
            request=req_mp3,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        assert isinstance(opts_mp3["outtmpl"], dict)
        assert "chapter" in opts_mp3["outtmpl"]
        pp_keys = [p["key"] for p in opts_mp3["postprocessors"]]
        assert "FFmpegSplitChapters" in pp_keys

        # Video mode
        req_vid = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.VIDEO,
            video_quality=VideoQuality.P1080,
            split_chapters=True,
        )
        opts_vid = mgr._build_ydl_options(
            task_id="chapter-vid-test",
            request=req_vid,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )
        assert isinstance(opts_vid["outtmpl"], dict)
        assert "chapter" in opts_vid["outtmpl"]
        pp_vid_keys = [p["key"] for p in opts_vid["postprocessors"]]
        assert "FFmpegSplitChapters" in pp_vid_keys

        mgr.shutdown()

