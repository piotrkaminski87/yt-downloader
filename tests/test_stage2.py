"""Stage 2 Test Suite: Input Validation, yt-dlp Configuration, and Task Pipeline.

Verifies:
- ASVS V5 & V12: Strict URL Allowlisting and SSRF Immunity
- ASVS V7: Sanitized Error Handling
- REST endpoints: POST /api/tasks, GET /api/tasks, DELETE /api/tasks/{task_id}
- WebSocket /ws/progress connection and initial task snapshot streaming
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.downloader import TaskManager
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    TaskStatus,
    VideoQuality,
    validate_youtube_url,
)
from backend.app.security import generate_session_token
from backend.app.server import create_app


class TestURLValidationAndSSRFDefense:
    """OWASP ASVS V5: Input Validation & SSRF Prevention."""

    @pytest.mark.parametrize(
        "valid_url",
        [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/abcdefghijk",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        ],
    )
    def test_valid_youtube_urls_accepted(self, valid_url: str) -> None:
        """Legitimate HTTPS YouTube URLs must pass validation."""
        assert validate_youtube_url(valid_url) == valid_url

    @pytest.mark.parametrize(
        "invalid_url, reason_match",
        [
            # Protocol smuggling / non-HTTPS
            ("http://www.youtube.com/watch?v=dQw4w9WgXcQ", "Only 'https://' is allowed"),
            ("file:///etc/passwd", "Only 'https://' is allowed"),
            ("ftp://youtube.com/video", "Only 'https://' is allowed"),
            ("gopher://youtube.com/1", "Only 'https://' is allowed"),
            # SSRF via direct IP address or loopback pivot
            ("https://127.0.0.1/watch?v=123", "Direct IP address URLs are strictly prohibited"),
            ("https://169.254.169.254/latest/meta-data/", "Direct IP address URLs are strictly prohibited"),
            ("https://192.168.1.1/admin", "Direct IP address URLs are strictly prohibited"),
            ("https://[::1]/watch", "Direct IP address URLs are strictly prohibited"),
            # Unallowed / spoofed domains
            ("https://attacker-youtube.com/watch?v=123", "Prohibited domain"),
            ("https://evil.com/video.mp4", "Prohibited domain"),
            ("https://notyoutube.com/watch", "Prohibited domain"),
            # Userinfo in authority (@ symbol trick)
            ("https://youtube.com@evil.com/watch", "userinfo credentials"),
            # Missing or invalid path
            ("https://youtu.be/", "missing video ID"),
            ("https://www.youtube.com/profile/settings", "must point to a video"),
        ],
    )
    def test_prohibited_and_malicious_urls_rejected(self, invalid_url: str, reason_match: str) -> None:
        """Malicious and non-YouTube URLs must be strictly rejected."""
        with pytest.raises(ValueError, match=reason_match):
            validate_youtube_url(invalid_url)


class TestDownloadManagerPipeline:
    """Unit tests for TaskManager queue, cancellation, and options builder."""

    def test_enqueue_task_initial_state(self, tmp_path: Path) -> None:
        """Enqueued task must start in QUEUED state with valid UUID."""
        mgr = TaskManager(max_concurrent_downloads=1, allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            audio_bitrate=AudioBitrate.B320,
            target_dir=str(tmp_path),
        )

        # Mock executor to avoid running real network downloads in unit test
        with patch.object(mgr._executor, "submit"):
            task = mgr.enqueue_task(req)

        assert task.status == TaskStatus.QUEUED
        assert task.mode == DownloadMode.MP3
        assert task.audio_bitrate == AudioBitrate.B320
        assert task.progress_percent == 0.0
        assert mgr.get_task(task.task_id) is not None
        mgr.shutdown()

    def test_cancel_task_success(self, tmp_path: Path) -> None:
        """Queued task cancellation must succeed and update status to CANCELLED."""
        mgr = TaskManager(max_concurrent_downloads=1, allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            target_dir=str(tmp_path),
        )

        with patch.object(mgr._executor, "submit"):
            task = mgr.enqueue_task(req)

        cancelled = mgr.cancel_task(task.task_id)
        assert cancelled is True

        updated = mgr.get_task(task.task_id)
        assert updated is not None
        assert updated.status == TaskStatus.CANCELLED

        # Subsequent cancel on terminal state must return False
        assert mgr.cancel_task(task.task_id) is False
        mgr.shutdown()

    def test_build_ydl_options_mp3_libmp3lame(self, tmp_path: Path) -> None:
        """yt-dlp options for MP3 mode must configure FFmpegExtractAudio with libmp3lame."""
        import threading
        mgr = TaskManager(max_concurrent_downloads=1)
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            audio_bitrate=AudioBitrate.B192,
        )

        opts = mgr._build_ydl_options(
            task_id="test-123",
            request=req,
            output_dir=tmp_path,
            cancel_event=threading.Event(),
            ffmpeg_path=tmp_path / "ffmpeg.exe",
        )

        assert opts["restrictfilenames"] is True
        assert opts["windowsfilenames"] is True
        assert opts["noplaylist"] is True
        assert opts["format"] == "bestaudio/best"
        assert len(opts["postprocessors"]) == 2
        assert opts["postprocessors"][0]["key"] == "FFmpegExtractAudio"
        assert opts["postprocessors"][0]["preferredcodec"] == "mp3"
        assert opts["postprocessors"][0]["preferredquality"] == "192"
        assert opts["postprocessors"][1] == {
            "key": "FFmpegMetadata",
            "add_metadata": False,
            "add_chapters": True,
        }
        assert opts["postprocessor_args"]["ExtractAudio"] == ["-codec:a", "libmp3lame"]
        mgr.shutdown()


class TestServerTaskEndpoints:
    """Integration tests for Task REST endpoints and WebSocket stream."""

    @pytest.fixture
    def token(self) -> str:
        return generate_session_token(32)

    @pytest.fixture
    def test_app(self, token: str, tmp_path: Path):
        cfg = Settings(
            APP_NAME="Task Test App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        return create_app(session_token=token, app_settings=cfg, allowed_download_roots=[tmp_path])

    def test_create_task_endpoint(self, test_app, token: str, tmp_path: Path) -> None:
        """POST /api/tasks must create a task and return HTTP 201."""
        client = TestClient(test_app)
        payload = {
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "mode": "mp3",
            "audio_bitrate": "320",
            "target_dir": str(tmp_path),
        }

        with patch("backend.app.downloader.task_manager._executor.submit"):
            response = client.post(
                "/api/tasks",
                json=payload,
                headers={"X-App-Token": token},
            )

        assert response.status_code == 201
        data = response.json()
        assert data["url"] == payload["url"]
        assert data["status"] == "queued"
        assert "task_id" in data

    def test_list_and_get_tasks_endpoint(self, test_app, token: str, tmp_path: Path) -> None:
        """GET /api/tasks and GET /api/tasks/{id} must retrieve task details."""
        client = TestClient(test_app)
        payload = {
            "url": "https://youtu.be/dQw4w9WgXcQ",
            "mode": "video",
            "video_quality": "720p",
            "target_dir": str(tmp_path),
        }

        with patch("backend.app.downloader.task_manager._executor.submit"):
            create_resp = client.post(
                "/api/tasks",
                json=payload,
                headers={"X-App-Token": token},
            )

        task_id = create_resp.json()["task_id"]

        # List tasks
        list_resp = client.get("/api/tasks", headers={"X-App-Token": token})
        assert list_resp.status_code == 200
        tasks = list_resp.json()["tasks"]
        assert any(t["task_id"] == task_id for t in tasks)

        # Get single task
        single_resp = client.get(f"/api/tasks/{task_id}", headers={"X-App-Token": token})
        assert single_resp.status_code == 200
        assert single_resp.json()["task_id"] == task_id

    def test_cancel_task_endpoint(self, test_app, token: str, tmp_path: Path) -> None:
        """DELETE /api/tasks/{id} must cancel the task."""
        client = TestClient(test_app)
        payload = {
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "target_dir": str(tmp_path),
        }

        with patch("backend.app.downloader.task_manager._executor.submit"):
            create_resp = client.post(
                "/api/tasks",
                json=payload,
                headers={"X-App-Token": token},
            )
        task_id = create_resp.json()["task_id"]

        del_resp = client.delete(f"/api/tasks/{task_id}", headers={"X-App-Token": token})
        assert del_resp.status_code == 200
        assert del_resp.json()["cancelled"] is True

    def test_websocket_progress_streaming(self, test_app, token: str) -> None:
        """Connecting to /ws/progress must receive initial snapshot of current tasks."""
        client = TestClient(test_app)
        with client.websocket_connect(f"/ws/progress?token={token}") as ws:
            snapshot = ws.receive_json()
            assert snapshot["event"] == "snapshot"
            assert "tasks" in snapshot
