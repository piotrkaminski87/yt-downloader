"""Unit tests for Stage 4.5 enhancements.

Covers:
- Pro-Grade MP3 Metadata (ID3v2, thumbnail cover art conversion to JPG)
- Loudness normalization (EBU R128)
- SponsorBlock segment stripping
- Resiliency, jitter, and resume support (continuedl, retries)
- Disk space verification guard (StorageAccessError)
- Disk space REST endpoint (GET /api/system/disk-space)
- Batch preview REST endpoint (POST /api/preview-batch)
"""

from __future__ import annotations

import collections
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.downloader import TaskManager, task_manager
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    VideoQuality,
)
from backend.app.security import (
    StorageAccessError,
    generate_session_token,
    verify_sufficient_disk_space,
)
from backend.app.server import create_app


# Helper namedtuple mimicking shutil._ntuple_diskusage
_DiskUsage = collections.namedtuple("usage", ["total", "used", "free"])


class TestDiskSpaceGuard:
    """OWASP ASVS V12.3: Storage and Disk Space Verification."""

    def test_verify_sufficient_disk_space_success(self, tmp_path: Path) -> None:
        """When disk free space is above min_free_mb, verification returns available free MB."""
        fake_usage = _DiskUsage(
            total=100 * 1024 * 1024 * 1024,
            used=90 * 1024 * 1024 * 1024,
            free=10 * 1024 * 1024 * 1024,
        )
        with patch("shutil.disk_usage", return_value=fake_usage):
            free_mb = verify_sufficient_disk_space(tmp_path, min_free_mb=500)
            assert free_mb >= 10000

    def test_verify_sufficient_disk_space_insufficient(self, tmp_path: Path) -> None:
        """When disk free space is below threshold, StorageAccessError is raised."""
        fake_usage = _DiskUsage(
            total=100 * 1024 * 1024 * 1024,
            used=99 * 1024 * 1024 * 1024,
            free=100 * 1024 * 1024,
        )
        with patch("shutil.disk_usage", return_value=fake_usage):
            with pytest.raises(StorageAccessError) as exc_info:
                verify_sufficient_disk_space(tmp_path, min_free_mb=500)
            assert "Insufficient disk space" in str(exc_info.value)

    def test_verify_sufficient_disk_space_nonexistent_creates_or_finds_parent(
        self, tmp_path: Path
    ) -> None:
        """Non-existent directory checks existing parent directory disk space."""
        nested = tmp_path / "subdir" / "deep"
        fake_usage = _DiskUsage(
            total=50 * 1024 * 1024 * 1024,
            used=10 * 1024 * 1024 * 1024,
            free=40 * 1024 * 1024 * 1024,
        )
        with patch("shutil.disk_usage", return_value=fake_usage):
            free_mb = verify_sufficient_disk_space(nested, min_free_mb=500)
            assert free_mb >= 40000


class TestYdlOptionsStage4_5:
    """Tests for yt-dlp option configuration: metadata, normalization, SponsorBlock, retries."""

    def test_resiliency_and_resume_options_configured(self, tmp_path: Path) -> None:
        """Yt-dlp options must configure continuedl=True and retry/jitter parameters."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
        )
        opts = mgr._build_ydl_options(
            task_id="resilience-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        assert opts["continuedl"] is True
        assert opts["retries"] in (3, 5)
        assert opts["fragment_retries"] in (3, 5)
        assert opts["file_access_retries"] == 3
        assert opts["sleep_interval"] == 1
        assert opts["max_sleep_interval"] == 3
        mgr.shutdown()

    def test_mp3_options_embed_metadata(self, tmp_path: Path) -> None:
        """When embed_metadata=True, ID3v2 metadata and thumbnail convertor must be added."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            embed_metadata=True,
        )
        opts = mgr._build_ydl_options(
            task_id="meta-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        assert opts["writethumbnail"] is True
        pp_keys = [p["key"] for p in opts["postprocessors"]]
        assert "FFmpegExtractAudio" in pp_keys
        assert "FFmpegMetadata" in pp_keys
        assert "FFmpegThumbnailsConvertor" in pp_keys
        assert "EmbedThumbnail" in pp_keys
        mgr.shutdown()

    def test_mp3_options_audio_normalization(self, tmp_path: Path) -> None:
        """When normalize_audio=True, loudnorm filter arguments must be passed."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            normalize_audio=True,
        )
        opts = mgr._build_ydl_options(
            task_id="norm-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        extract_args = opts["postprocessor_args"]["ExtractAudio"]
        assert "-af" in extract_args
        assert "loudnorm=I=-16:TP=-1.5:LRA=11" in extract_args
        mgr.shutdown()

    def test_mp3_options_remove_sponsors(self, tmp_path: Path) -> None:
        """When remove_sponsors=True, SponsorBlock postprocessor must be configured."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            remove_sponsors=True,
        )
        opts = mgr._build_ydl_options(
            task_id="sponsor-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        pp_keys = [p["key"] for p in opts["postprocessors"]]
        assert "SponsorBlock" in pp_keys
        sb_pp = next(p for p in opts["postprocessors"] if p["key"] == "SponsorBlock")
        assert sb_pp["when"] == "pre_process"
        assert "sponsor" in sb_pp["categories"]
        mgr.shutdown()

    def test_video_options_with_metadata_and_sponsors(self, tmp_path: Path) -> None:
        """In Video mode, embed_metadata and remove_sponsors are configured accordingly."""
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.VIDEO,
            video_quality=VideoQuality.P1080,
            embed_metadata=True,
            remove_sponsors=True,
        )
        opts = mgr._build_ydl_options(
            task_id="video-enh-test",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        assert "bestvideo[height<=1080]" in opts["format"]
        pp_keys = [p["key"] for p in opts["postprocessors"]]
        assert "FFmpegMetadata" in pp_keys
        assert "SponsorBlock" in pp_keys
        mgr.shutdown()


class TestServerEndpointsStage4_5:
    """Tests for new REST endpoints in server.py."""

    @pytest.fixture
    def token(self) -> str:
        return generate_session_token(32)

    @pytest.fixture
    def test_app(self, token: str, tmp_path: Path):
        cfg = Settings(
            APP_NAME="Stage 4.5 Test App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        app = create_app(session_token=token, app_settings=cfg, allowed_download_roots=[tmp_path])
        return app

    def test_get_disk_space_success(self, test_app, token: str, tmp_path: Path) -> None:
        """GET /api/system/disk-space returns valid disk capacity figures for allowlisted path."""
        client = TestClient(test_app)

        fake_usage = _DiskUsage(
            total=100 * 1024 * 1024 * 1024,
            used=60 * 1024 * 1024 * 1024,
            free=40 * 1024 * 1024 * 1024,
        )
        with patch("shutil.disk_usage", return_value=fake_usage):
            resp = client.get(
                f"/api/system/disk-space?path={tmp_path}",
                headers={"X-App-Token": token},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert "free_bytes" in data
            assert "free_mb" in data
            assert "total_mb" in data
            assert "percent_free" in data
            assert data["free_mb"] > 0

    def test_get_disk_space_unauthorized(self, test_app) -> None:
        """GET /api/system/disk-space rejects requests missing valid X-App-Token with 403."""
        client = TestClient(test_app)
        resp = client.get("/api/system/disk-space")
        assert resp.status_code == 403

    def test_preview_batch_success(self, test_app, token: str) -> None:
        """POST /api/preview-batch extracts metadata previews without downloading."""
        client = TestClient(test_app)

        mock_info = {
            "title": "Never Gonna Give You Up",
            "duration": 213,
            "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            "uploader": "Rick Astley",
        }

        with patch("yt_dlp.YoutubeDL") as mock_ydl_cls:
            mock_inst = MagicMock()
            mock_ydl_cls.return_value.__enter__.return_value = mock_inst
            mock_inst.extract_info.return_value = mock_info

            resp = client.post(
                "/api/preview-batch",
                json={"raw_text": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                headers={"X-App-Token": token},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["total_items"] == 1
            assert data["items"][0]["title"] == "Never Gonna Give You Up"
            assert data["items"][0]["duration_seconds"] == 213
            assert data["items"][0]["channel"] == "Rick Astley"

    def test_preview_batch_empty_input(self, test_app, token: str) -> None:
        """POST /api/preview-batch with no valid URLs returns empty items list."""
        client = TestClient(test_app)
        resp = client.post(
            "/api/preview-batch",
            json={"raw_text": "hello world non-link text"},
            headers={"X-App-Token": token},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_items"] == 0
        assert data["items"] == []

    def test_batch_create_tasks_propagates_audio_options(self, test_app, token: str) -> None:
        """POST /api/tasks/batch propagates audio enhancement toggles to task_manager."""
        import time
        from backend.app.schemas import TaskProgress, TaskStatus
        client = TestClient(test_app)

        real_task = TaskProgress(
            task_id="mock-id",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            video_quality=VideoQuality.P1080,
            audio_bitrate=AudioBitrate.B320,
            status=TaskStatus.QUEUED,
            created_at=time.time(),
            updated_at=time.time(),
        )

        with patch("backend.app.server.task_manager.enqueue_task", return_value=real_task) as mock_enqueue:
            resp = client.post(
                "/api/tasks/batch",
                json={
                    "raw_text": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "mode": "mp3",
                    "quality": "320",
                    "embed_metadata": True,
                    "normalize_audio": True,
                    "remove_sponsors": True,
                },
                headers={"X-App-Token": token},
            )
            assert resp.status_code == 201
            assert mock_enqueue.called
            call_arg = mock_enqueue.call_args[0][0]
            assert call_arg.embed_metadata is True
            assert call_arg.normalize_audio is True
            assert call_arg.remove_sponsors is True
