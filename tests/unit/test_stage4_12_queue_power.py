"""Unit Tests for Queue Concurrency Limiting, Pause/Resume, and Post-Queue Power Actions."""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import pytest

from backend.app.config import Settings
from backend.app.downloader import TaskManager
from backend.app.power import PowerAction, abort_shutdown, execute_power_action
from backend.app.queue_manager import QueueManager
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    TaskProgress,
    TaskStatus,
    VideoQuality,
)
from backend.app.server import create_app


class TestQueueManagerConcurrency:
    """Verifies QueueManager semaphore limits and dynamic adjustment."""

    def test_concurrency_clamping(self) -> None:
        qm = QueueManager(max_concurrent=2)
        assert qm.max_concurrent == 2

        # Clamp below min (1)
        qm.set_max_concurrent(0)
        assert qm.max_concurrent == 1

        # Clamp above max (5)
        qm.set_max_concurrent(10)
        assert qm.max_concurrent == 5

        # Mid-range adjustment
        qm.set_max_concurrent(3)
        assert qm.max_concurrent == 3

    def test_post_queue_action_configuration(self) -> None:
        qm = QueueManager()
        assert qm.get_post_queue_action() == "none"

        assert qm.set_post_queue_action("sleep") == "sleep"
        assert qm.get_post_queue_action() == "sleep"

        assert qm.set_post_queue_action("shutdown") == "shutdown"
        assert qm.get_post_queue_action() == "shutdown"

        # Invalid defaults to none
        assert qm.set_post_queue_action("invalid_action") == "none"
        assert qm.get_post_queue_action() == "none"

    def test_check_and_trigger_post_queue(self) -> None:
        qm = QueueManager()
        qm.set_post_queue_action("quit")

        with patch("backend.app.queue_manager.execute_power_action") as mock_exec:
            # Active tasks remain -> no trigger
            triggered = qm.check_and_trigger_post_queue(
                total_files=2, active_files=1, queued_files=0, completed_files=1, failed_files=0
            )
            assert not triggered
            mock_exec.assert_not_called()

            # All finished -> triggers once
            triggered = qm.check_and_trigger_post_queue(
                total_files=2, active_files=0, queued_files=0, completed_files=2, failed_files=0
            )
            assert triggered
            mock_exec.assert_called_once_with("quit")

            # Second check does not re-trigger
            mock_exec.reset_mock()
            assert not qm.check_and_trigger_post_queue(
                total_files=2, active_files=0, queued_files=0, completed_files=2, failed_files=0
            )
            mock_exec.assert_not_called()


class TestPauseAndResumeLifecycle:
    """Verifies pause and resume mechanics in TaskManager."""

    def test_pause_and_resume_task(self, tmp_path) -> None:
        tm = TaskManager(max_concurrent_downloads=2, allowed_roots=[tmp_path])
        req = CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode=DownloadMode.MP3,
            video_quality=VideoQuality.P1080,
            audio_bitrate=AudioBitrate.B320,
            target_dir=str(tmp_path),
        )

        # Mock download execution
        with patch.object(tm._executor, "submit"):
            task = tm.enqueue_task(req)
            assert task.status == TaskStatus.QUEUED

            # Pause task
            paused = tm.pause_task(task.task_id)
            assert paused is not None
            assert paused.status == TaskStatus.PAUSED
            assert tm.get_task(task.task_id).status == TaskStatus.PAUSED

            # Resume task
            resumed = tm.resume_task(task.task_id)
            assert resumed is not None
            assert resumed.status == TaskStatus.QUEUED
            assert tm.get_task(task.task_id).status == TaskStatus.QUEUED


class TestServerPowerAndTaskRoutes:
    """Verifies REST endpoints for power actions and task pause/resume."""

    @pytest.fixture
    def test_env(self, tmp_path):
        token = "test-session-token-queue-power"
        cfg = Settings(
            BASE_DIR=tmp_path,
            PORT=0,
            DEFAULT_DOWNLOAD_DIR=tmp_path,
            SESSION_TOKEN=token,
        )
        app = create_app(session_token=token, app_settings=cfg, allowed_download_roots=[tmp_path])
        client = TestClient(app)
        headers = {"X-App-Token": token}
        return client, headers, token, tmp_path

    def test_power_action_get_and_post(self, test_env) -> None:
        client, headers, _, _ = test_env

        # Get initial action
        res = client.get("/api/power/action", headers=headers)
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

        # Update action
        res = client.post("/api/power/action", json={"action": "sleep"}, headers=headers)
        assert res.status_code == 200
        assert res.json()["action"] == "sleep"

        # Verify persisted
        res = client.get("/api/power/action", headers=headers)
        assert res.json()["action"] == "sleep"

        # Reset to none
        client.post("/api/power/action", json={"action": "none"}, headers=headers)

    def test_power_abort_endpoint(self, test_env) -> None:
        client, headers, _, _ = test_env
        with patch("backend.app.power.abort_shutdown", return_value=True):
            res = client.post("/api/power/abort", headers=headers)
            assert res.status_code == 200
            assert res.json()["aborted"] is True

    def test_task_pause_resume_endpoints(self, test_env) -> None:
        client, headers, _, tmp_path = test_env

        # 404 for unknown task
        res = client.post("/api/tasks/nonexistent/pause", headers=headers)
        assert res.status_code == 404

        res = client.post("/api/tasks/nonexistent/resume", headers=headers)
        assert res.status_code == 404

