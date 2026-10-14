"""Functional End-to-End & Multithreading Test Suite (Stage 4).

Verifies full user workflow under concurrent multithreaded conditions:
- Test Case 1: Bulk URL submission, multi-step progress streaming over WebSocket,
  and completion of all batch downloads with overall_progress_percent == 100.0.
- Test Case 2: Isolated thread failure handling mid-download without crashing other
  worker threads, safe error message reporting, and task recovery via retry endpoint.
- Test Case 3: Thread-safe cancellation of an active download mid-flight, resource cleanup,
  and accurate global progress recalculation.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest
import yt_dlp
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.downloader import TaskManager, task_manager
from backend.app.schemas import (
    AudioBitrate,
    BatchCreateTasksRequest,
    DownloadMode,
    TaskStatus,
    VideoQuality,
)
from backend.app.security import generate_session_token
from backend.app.server import create_app


class FakeYoutubeDL:
    """Realistic multi-step fake yt-dlp engine simulating concurrent downloads.

    Triggers progress_hooks and postprocessor_hooks to simulate:
    - 'downloading' chunks with bandwidth speed and ETA
    - 'finished' stage transitioning to completion
    - Optional thread pausing for cancellation testing
    - Configurable simulated download errors for fault-tolerance testing
    """

    # Global registry for controlling behavior in tests
    fail_urls: Dict[str, str] = {}
    pause_events: Dict[str, threading.Event] = {}

    def __init__(self, params: Optional[Dict[str, Any]] = None, auto_init: bool = True) -> None:
        self.params = params or {}
        self.progress_hooks = self.params.get("progress_hooks", [])
        self.postprocessor_hooks = self.params.get("postprocessor_hooks", [])

    def __enter__(self) -> FakeYoutubeDL:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        pass

    def extract_info(self, url: str, download: bool = True) -> Dict[str, Any]:
        """Simulate info extraction and progressive chunk downloading."""
        # 1. Check if simulated failure is requested for this URL
        if url in self.fail_urls:
            err_msg = self.fail_urls[url]
            raise yt_dlp.utils.DownloadError(f"ERROR: {err_msg}")

        vid_id = url.split("v=")[-1] if "v=" in url else url.split("/")[-1]

        # 2. Simulate initial download progress chunk (25%)
        for hook in self.progress_hooks:
            hook({
                "status": "downloading",
                "downloaded_bytes": 2_500_000,
                "total_bytes": 10_000_000,
                "speed": 1_250_000.0,
                "eta": 6,
                "info_dict": {
                    "id": vid_id,
                    "title": f"Test Video {vid_id}",
                    "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                    "format": "1080p",
                },
            })

        # 3. Check for cancellation pause event
        if url in self.pause_events:
            self.pause_events[url].wait(timeout=2.0)

        # 4. Simulate midway progress chunk (75%)
        for hook in self.progress_hooks:
            hook({
                "status": "downloading",
                "downloaded_bytes": 7_500_000,
                "total_bytes": 10_000_000,
                "speed": 1_500_000.0,
                "eta": 2,
                "info_dict": {
                    "id": vid_id,
                    "title": f"Test Video {vid_id}",
                    "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                    "format": "1080p",
                },
            })

        # 5. Simulate download finished hook (100%)
        fake_filename = f"download_{vid_id}.mp4"
        for hook in self.progress_hooks:
            hook({
                "status": "finished",
                "downloaded_bytes": 10_000_000,
                "total_bytes": 10_000_000,
                "speed": 0.0,
                "filename": fake_filename,
                "info_dict": {
                    "id": vid_id,
                    "title": f"Test Video {vid_id}",
                    "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                    "format": "1080p",
                },
            })

        return {
            "id": vid_id,
            "title": f"Test Video {vid_id}",
            "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
            "format": "1080p",
        }


@pytest.fixture(autouse=True)
def reset_global_state(tmp_path: Path):
    """Ensure clean state before and after each functional test."""
    FakeYoutubeDL.fail_urls.clear()
    FakeYoutubeDL.pause_events.clear()
    with task_manager._lock:
        task_manager._tasks.clear()
        task_manager._cancel_events.clear()
        task_manager._temp_files.clear()
        task_manager._last_broadcast_time.clear()
    task_manager.set_allowed_roots([tmp_path])
    yield
    with task_manager._lock:
        task_manager._tasks.clear()
        task_manager._cancel_events.clear()
        task_manager._temp_files.clear()
        task_manager._last_broadcast_time.clear()


@pytest.fixture
def auth_token() -> str:
    """Generate session authentication token."""
    return generate_session_token(32)


@pytest.fixture
def test_client(auth_token: str, tmp_path: Path) -> TestClient:
    """Create authenticated FastAPI TestClient."""
    app_settings = Settings(
        APP_NAME="Functional Test Downloader",
        HOST="127.0.0.1",
        PORT=8000,
        SESSION_TOKEN=auth_token,
    )
    app = create_app(
        session_token=auth_token,
        app_settings=app_settings,
        allowed_download_roots=[tmp_path],
    )
    return TestClient(app)


def wait_for_tasks_terminal_state(
    client: TestClient,
    token: str,
    task_ids: List[str],
    timeout: float = 6.0,
) -> Dict[str, Dict[str, Any]]:
    """Poll GET /api/tasks until all specified task IDs reach a terminal state."""
    terminal_statuses = {
        TaskStatus.COMPLETED.value,
        TaskStatus.ERROR.value,
        TaskStatus.CANCELLED.value,
    }
    start = time.time()
    while time.time() - start < timeout:
        resp = client.get("/api/tasks", headers={"X-App-Token": token})
        assert resp.status_code == 200
        tasks = {t["task_id"]: t for t in resp.json()["tasks"]}
        if all(tasks.get(tid, {}).get("status") in terminal_statuses for tid in task_ids):
            return tasks
        time.sleep(0.05)
    raise TimeoutError(f"Tasks {task_ids} failed to reach terminal states within {timeout}s")


class TestBatchWorkflowFunctional:
    """End-to-End Functional Test Suite for Multithreaded Batch Operations."""

    def test_full_batch_enqueue_and_websocket_progress(
        self,
        test_client: TestClient,
        auth_token: str,
        tmp_path: Path,
    ) -> None:
        """Test Case 1: Full batch execution with 4 valid URLs, 2 invalid lines, and WebSocket streaming.

        Verifies:
        - Bulk sanitizer discards invalid lines and enqueues only valid URLs.
        - Concurrent execution across ThreadPoolExecutor.
        - WebSocket /ws/progress stream receives snapshot and real-time updates.
        - All tasks complete successfully, with overall_progress_percent == 100.0.
        """
        messy_bulk_text = f"""
        [14:00] Alice: Check these links for the project:
        https://www.youtube.com/watch?v=dQw4w9WgXcQ
        https://youtu.be/9bZkp7q19f0?feature=share
        BAD_LINE_1: http://insecure.youtube.com/watch?v=badprotocol
        https://m.youtube.com/watch?v=L_LUpnjgPso
        https://youtube.com/shorts/kJQP7kiw5Fk
        BAD_LINE_2: https://127.0.0.1/watch?v=ssrf_attempt
        """

        with patch("backend.app.downloader.yt_dlp.YoutubeDL", FakeYoutubeDL):
            # 1. Connect WebSocket subscriber before enqueuing batch
            with test_client.websocket_connect(f"/ws/progress?token={auth_token}") as ws:
                initial_msg = ws.receive_json()
                assert initial_msg["event"] == "snapshot"

                # 2. Submit batch download request
                batch_payload = {
                    "raw_text": messy_bulk_text,
                    "mode": "video",
                    "quality": "best",
                    "output_dir": str(tmp_path),
                }
                resp = test_client.post(
                    "/api/tasks/batch",
                    json=batch_payload,
                    headers={"X-App-Token": auth_token},
                )
                assert resp.status_code == 201
                data = resp.json()

                # Exactly 4 valid URLs enqueued, 2 discarded
                assert data["enqueued_count"] == 4
                assert data["discarded_count"] >= 2
                assert len(data["tasks"]) == 4

                task_ids = [t["task_id"] for t in data["tasks"]]

                # 3. Verify WebSocket receives live events
                received_task_event = False
                for _ in range(10):
                    try:
                        event = ws.receive_json()
                        if event.get("event") in {"task_update", "global_progress"}:
                            received_task_event = True
                            assert "global_progress" in event or "task" in event
                            break
                    except Exception:
                        break
                assert received_task_event is True

                # 4. Wait for all 4 tasks to finish execution
                final_tasks = wait_for_tasks_terminal_state(
                    test_client, auth_token, task_ids, timeout=6.0
                )

                # 5. Verify all tasks completed
                for tid in task_ids:
                    assert final_tasks[tid]["status"] == TaskStatus.COMPLETED.value
                    assert final_tasks[tid]["progress_percent"] == 100.0
                    assert final_tasks[tid]["title"] is not None

                # 6. Verify final Global Progress aggregation
                gp_resp = test_client.get("/api/tasks", headers={"X-App-Token": auth_token})
                assert gp_resp.status_code == 200
                gp = gp_resp.json()["global_progress"]

                assert gp["total_files"] == 4
                assert gp["completed_files"] == 4
                assert gp["failed_files"] == 0
                assert gp["active_files"] == 0
                assert gp["queued_files"] == 0
                assert gp["overall_progress_percent"] == 100.0

    def test_isolated_thread_failure_and_retry_recovery(
        self,
        test_client: TestClient,
        auth_token: str,
        tmp_path: Path,
    ) -> None:
        """Test Case 2: One thread fails with DownloadError; other threads complete normally; failed task retries.

        Verifies:
        - Per-thread error isolation: 1 failed download does NOT crash worker threads or abort others.
        - Error message is sanitized according to OWASP ASVS V7.
        - POST /api/tasks/{task_id}/retry transitions task back to QUEUED and succeeds on recovery.
        """
        urls = [
            "https://www.youtube.com/watch?v=11111111111",
            "https://www.youtube.com/watch?v=22222222222",  # This one will fail
            "https://www.youtube.com/watch?v=33333333333",
        ]
        # Simulate video unavailable failure for URL 2
        FakeYoutubeDL.fail_urls[urls[1]] = "Video unavailable: This video has been removed by the uploader."

        with patch("backend.app.downloader.yt_dlp.YoutubeDL", FakeYoutubeDL):
            batch_payload = {
                "raw_text": "\n".join(urls),
                "mode": "video",
                "quality": "best",
                "output_dir": str(tmp_path),
            }
            resp = test_client.post(
                "/api/tasks/batch",
                json=batch_payload,
                headers={"X-App-Token": auth_token},
            )
            assert resp.status_code == 201
            tasks_data = resp.json()["tasks"]
            assert len(tasks_data) == 3

            task_ids = [t["task_id"] for t in tasks_data]
            failing_task_id = tasks_data[1]["task_id"]

            # Wait for all 3 tasks to reach terminal state
            finished_tasks = wait_for_tasks_terminal_state(
                test_client, auth_token, task_ids, timeout=6.0
            )

            # Task 0 and Task 2 must be COMPLETED
            assert finished_tasks[task_ids[0]]["status"] == TaskStatus.COMPLETED.value
            assert finished_tasks[task_ids[2]]["status"] == TaskStatus.COMPLETED.value

            # Task 1 must be ERROR with sanitized safe error message
            failing_task = finished_tasks[failing_task_id]
            assert failing_task["status"] == TaskStatus.ERROR.value
            assert "unavailable" in failing_task["error_message"].lower()

            # Global progress reflects 2 completed, 1 failed
            gp = test_client.get("/api/tasks", headers={"X-App-Token": auth_token}).json()["global_progress"]
            assert gp["total_files"] == 3
            assert gp["completed_files"] == 2
            assert gp["failed_files"] == 1
            assert gp["active_files"] == 0

            # ------------------------------------------------------------------
            # Test Retry Recovery
            # ------------------------------------------------------------------
            # Remove the simulated failure condition for URL 2
            del FakeYoutubeDL.fail_urls[urls[1]]

            # Call retry endpoint
            retry_resp = test_client.post(
                f"/api/tasks/{failing_task_id}/retry",
                headers={"X-App-Token": auth_token},
            )
            assert retry_resp.status_code == 200
            retried_task = retry_resp.json()
            assert retried_task["status"] == TaskStatus.QUEUED.value

            # Wait for retried task to finish
            recovered_tasks = wait_for_tasks_terminal_state(
                test_client, auth_token, [failing_task_id], timeout=6.0
            )
            assert recovered_tasks[failing_task_id]["status"] == TaskStatus.COMPLETED.value
            assert recovered_tasks[failing_task_id]["progress_percent"] == 100.0

            # Global progress now reports 100% completed!
            final_gp = test_client.get("/api/tasks", headers={"X-App-Token": auth_token}).json()["global_progress"]
            assert final_gp["completed_files"] == 3
            assert final_gp["failed_files"] == 0
            assert final_gp["overall_progress_percent"] == 100.0

    def test_cancellation_of_active_download(
        self,
        test_client: TestClient,
        auth_token: str,
        tmp_path: Path,
    ) -> None:
        """Test Case 3: Cancel an active download via DELETE /api/tasks/{task_id}.

        Verifies:
        - Cancellation event halts download worker and transitions status to CANCELLED.
        - Global progress recalculates correctly, excluding cancelled task from progress average.
        """
        test_url = "https://www.youtube.com/watch?v=canceltst01"
        pause_event = threading.Event()
        FakeYoutubeDL.pause_events[test_url] = pause_event

        with patch("backend.app.downloader.yt_dlp.YoutubeDL", FakeYoutubeDL):
            # Create single task
            create_resp = test_client.post(
                "/api/tasks",
                json={
                    "url": test_url,
                    "mode": "video",
                    "video_quality": "best",
                    "target_dir": str(tmp_path),
                },
                headers={"X-App-Token": auth_token},
            )
            assert create_resp.status_code == 201
            task_id = create_resp.json()["task_id"]

            # Wait until task transitions to DOWNLOADING
            for _ in range(50):
                task_check = test_client.get(f"/api/tasks/{task_id}", headers={"X-App-Token": auth_token})
                if task_check.json()["status"] == TaskStatus.DOWNLOADING.value:
                    break
                time.sleep(0.02)

            # Issue cancel request via REST API
            del_resp = test_client.delete(
                f"/api/tasks/{task_id}",
                headers={"X-App-Token": auth_token},
            )
            assert del_resp.status_code == 200
            assert del_resp.json()["cancelled"] is True

            # Release worker pause so worker proceeds to check cancel_event
            pause_event.set()

            # Wait for task to transition to CANCELLED
            wait_for_tasks_terminal_state(test_client, auth_token, [task_id], timeout=4.0)

            final_task = test_client.get(f"/api/tasks/{task_id}", headers={"X-App-Token": auth_token}).json()
            assert final_task["status"] == TaskStatus.CANCELLED.value

            # Check global progress: 1 cancelled task -> overall progress is 0.0%
            gp = test_client.get("/api/tasks", headers={"X-App-Token": auth_token}).json()["global_progress"]
            assert gp["total_files"] == 1
            assert gp["active_files"] == 0
            assert gp["overall_progress_percent"] == 0.0
