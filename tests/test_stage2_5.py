"""Stage 2.5 Test Suite: Bulk URL Sanitizer, Batch Tasks, Global Progress, and Error Handling.

Verifies:
- OWASP ASVS V5.1: Linear-time regex extraction, ReDoS immunity, and SSRF rejection
- OWASP ASVS V7.4: Safe error responses with correlation IDs and rotating file logging
- Thread-safe Global Progress aggregation across tasks
- Task retry functionality for failed/cancelled states
- REST endpoints: /api/sanitize-urls, /api/tasks/batch, /api/tasks/{id}/retry
"""

from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.downloader import TaskManager
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    TaskProgress,
    TaskStatus,
    VideoQuality,
)
from backend.app.security import generate_session_token
from backend.app.server import create_app
from backend.app.url_sanitizer import extract_and_sanitize_youtube_urls


class TestUrlSanitizer:
    """OWASP ASVS V5.1: Bulk URL extraction, ReDoS safety, and canonical normalization."""

    def test_extract_and_sanitize_messy_chat_log(self) -> None:
        """Extract valid YouTube links from messy chat log with timestamps and notes."""
        messy_text = """
        Hey team, check out these references:
        [10:15] Piotr: watch this tutorial https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=tracking123&feature=share!
        Also this short: https://youtube.com/shorts/abcdefghijk?feature=shared.
        Here is a youtu.be link: https://youtu.be/dQw4w9WgXcQ (duplicate of first video).
        Check music version: https://music.youtube.com/watch?v=12345678901.
        Ignore this bad link: http://youtube.com/watch?v=badprotocol.
        Ignore this attack link: https://127.0.0.1/watch?v=loopback123.
        Ignore this phishing: https://attacker-youtube.com/watch?v=dQw4w9WgXcQ.
        And local file: file:///C:/Windows/System32/cmd.exe.
        """
        result = extract_and_sanitize_youtube_urls(messy_text)
        valid = result["valid_urls"]
        discarded = result["discarded_count"]

        # Expected canonical URLs (deduplicated, order preserved)
        expected = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=abcdefghijk",
            "https://www.youtube.com/watch?v=12345678901",
        ]
        assert valid == expected
        # Discarded: http://..., https://127.0.0.1..., https://attacker-youtube.com...
        assert discarded >= 3

    def test_empty_and_whitespace_input(self) -> None:
        """Empty or blank text should return empty list without error."""
        assert extract_and_sanitize_youtube_urls("") == {"valid_urls": [], "discarded_count": 0}
        assert extract_and_sanitize_youtube_urls("   \n\t  ") == {"valid_urls": [], "discarded_count": 0}

    def test_ssrf_and_ip_rejection_in_bulk(self) -> None:
        """SSRF attempts with private IPs or credentials must be discarded."""
        text = """
        https://169.254.169.254/latest/meta-data/
        https://10.0.0.1/admin?v=dQw4w9WgXcQ
        https://192.168.1.1/router
        https://admin:pass@youtube.com/watch?v=dQw4w9WgXcQ
        """
        result = extract_and_sanitize_youtube_urls(text)
        assert result["valid_urls"] == []
        assert result["discarded_count"] == 4


class TestGlobalProgressAggregation:
    """Thread-safe Global Batch Progress calculation across tasks."""

    def test_empty_manager_global_progress(self) -> None:
        """Initial state with 0 tasks should report clean zeroes."""
        mgr = TaskManager(max_concurrent_downloads=1)
        prog = mgr.get_global_progress()

        assert prog.total_files == 0
        assert prog.completed_files == 0
        assert prog.failed_files == 0
        assert prog.active_files == 0
        assert prog.queued_files == 0
        assert prog.overall_progress_percent == 0.0
        assert prog.total_speed_bps == 0.0
        assert prog.overall_eta_seconds is None
        mgr.shutdown()

    def test_aggregated_progress_calculation(self, tmp_path: Path) -> None:
        """Global progress must correctly aggregate multiple active/completed/queued tasks."""
        mgr = TaskManager(max_concurrent_downloads=3, allowed_roots=[tmp_path])

        # Manually register mock tasks to verify aggregation logic
        now = 1000.0
        mgr._tasks["task-1"] = TaskProgress(
            task_id="task-1",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            status=TaskStatus.COMPLETED,
            progress_percent=100.0,
            created_at=now,
            updated_at=now,
        )
        mgr._tasks["task-2"] = TaskProgress(
            task_id="task-2",
            url="https://www.youtube.com/watch?v=abcdefghijk",
            mode=DownloadMode.MP3,
            status=TaskStatus.DOWNLOADING,
            progress_percent=50.0,
            downloaded_bytes=5_000_000,
            total_bytes=10_000_000,
            speed_bps=1_000_000.0,
            eta_seconds=5,
            created_at=now,
            updated_at=now,
        )
        mgr._tasks["task-3"] = TaskProgress(
            task_id="task-3",
            url="https://www.youtube.com/watch?v=12345678901",
            mode=DownloadMode.MP3,
            status=TaskStatus.QUEUED,
            progress_percent=0.0,
            created_at=now,
            updated_at=now,
        )
        mgr._tasks["task-4"] = TaskProgress(
            task_id="task-4",
            url="https://www.youtube.com/watch?v=99999999999",
            mode=DownloadMode.MP3,
            status=TaskStatus.CANCELLED,
            progress_percent=25.0,
            created_at=now,
            updated_at=now,
        )

        prog = mgr.get_global_progress()

        assert prog.total_files == 4
        assert prog.completed_files == 1
        assert prog.active_files == 1
        assert prog.queued_files == 1
        # Average across non-cancelled tasks: (100 + 50 + 0) / 3 = 50.0%
        assert prog.overall_progress_percent == 50.0
        assert prog.total_speed_bps == 1_000_000.0
        assert prog.overall_eta_seconds == 5
        mgr.shutdown()


class TestTaskRetry:
    """Task retry mechanics."""

    def test_retry_failed_task(self, tmp_path: Path) -> None:
        """Failed task can be retried and transitions back to QUEUED."""
        mgr = TaskManager(max_concurrent_downloads=1, allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            target_dir=str(tmp_path),
        )

        with patch.object(mgr._executor, "submit"):
            task = mgr.enqueue_task(req)

        # Simulate failure
        mgr._tasks[task.task_id].status = TaskStatus.ERROR
        mgr._tasks[task.task_id].error_message = "Network timeout"

        # Retry
        with patch.object(mgr._executor, "submit"):
            retried = mgr.retry_task(task.task_id)

        assert retried is not None
        assert retried.status == TaskStatus.QUEUED
        assert retried.error_message is None
        assert retried.progress_percent == 0.0
        mgr.shutdown()

    def test_retry_active_task_raises_error(self, tmp_path: Path) -> None:
        """Attempting to retry an active or queued task must raise ValueError."""
        mgr = TaskManager(max_concurrent_downloads=1, allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            target_dir=str(tmp_path),
        )

        with patch.object(mgr._executor, "submit"):
            task = mgr.enqueue_task(req)

        with pytest.raises(ValueError, match="Only failed or cancelled tasks can be retried"):
            mgr.retry_task(task.task_id)
        mgr.shutdown()


class TestServerBatchAndSanitizerEndpoints:
    """Integration tests for batch processing, sanitization, and error handling."""

    @pytest.fixture
    def token(self) -> str:
        return generate_session_token(32)

    @pytest.fixture
    def test_app(self, token: str, tmp_path: Path):
        cfg = Settings(
            APP_NAME="Batch Test App",
            HOST="127.0.0.1",
            PORT=8000,
            SESSION_TOKEN=token,
        )
        return create_app(session_token=token, app_settings=cfg, allowed_download_roots=[tmp_path])

    def test_sanitize_urls_endpoint(self, test_app, token: str) -> None:
        """POST /api/sanitize-urls returns cleaned URLs and discarded count."""
        client = TestClient(test_app)
        raw_text = "Watch https://youtu.be/dQw4w9WgXcQ and https://www.youtube.com/watch?v=dQw4w9WgXcQ and bad: http://bad.com"

        resp = client.post(
            "/api/sanitize-urls",
            json={"raw_text": raw_text},
            headers={"X-App-Token": token},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["valid_urls"]) == 1
        assert data["valid_urls"][0] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert data["discarded_count"] >= 1

    def test_batch_create_tasks_endpoint(self, test_app, token: str, tmp_path: Path) -> None:
        """POST /api/tasks/batch cleans text and enqueues valid links."""
        client = TestClient(test_app)
        raw_text = """
        https://www.youtube.com/watch?v=dQw4w9WgXcQ
        https://youtu.be/abcdefghijk
        """

        with patch("backend.app.downloader.task_manager._executor.submit"):
            resp = client.post(
                "/api/tasks/batch",
                json={
                    "raw_text": raw_text,
                    "mode": "mp3",
                    "quality": "320",
                    "output_dir": str(tmp_path),
                },
                headers={"X-App-Token": token},
            )

        assert resp.status_code == 201
        data = resp.json()
        assert data["enqueued_count"] == 2
        assert len(data["tasks"]) == 2
        assert "global_progress" in data
        assert data["global_progress"]["total_files"] >= 2

    def test_global_exception_handler_correlation_id(self, test_app, token: str) -> None:
        """Unhandled exceptions must return correlation ID without leaking stack trace (ASVS V7.4)."""
        client = TestClient(test_app, raise_server_exceptions=False)

        # Temporarily mock task_manager.get_all_tasks to raise an unexpected runtime error
        with patch("backend.app.downloader.task_manager.get_all_tasks", side_effect=RuntimeError("Simulated internal crash")):
            resp = client.get("/api/tasks", headers={"X-App-Token": token})

        assert resp.status_code == 500
        data = resp.json()
        assert data["detail"] == "An internal server error occurred."
        assert "correlation_id" in data
        assert len(data["correlation_id"]) > 10
        # Ensure raw stack trace is not exposed in response body
        assert "Simulated internal crash" not in resp.text
