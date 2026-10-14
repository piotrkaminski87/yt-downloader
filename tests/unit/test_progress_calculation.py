"""Unit Tests for Global Master Progress Calculation.

Verifies:
- Thread-safe aggregation across concurrent tasks in diverse lifecycle states:
  queued, downloading, compressing_mp3, completed, error, cancelled
- Clamping and boundary safety ensuring overall_progress_percent is strictly in [0.0, 100.0]
- Concurrent multithreaded readers/writers without deadlocks or race conditions
- Aggregated download speeds and ETA estimations
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest

from backend.app.downloader import TaskManager
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    TaskProgress,
    TaskStatus,
    VideoQuality,
)


class TestGlobalProgressCalculation:
    """Test suite for thread-safe global batch progress aggregation."""

    def test_empty_task_manager_progress(self) -> None:
        """Verify baseline values when no tasks exist."""
        manager = TaskManager(max_concurrent_downloads=2)
        try:
            progress = manager.get_global_progress()
            assert progress.total_files == 0
            assert progress.completed_files == 0
            assert progress.failed_files == 0
            assert progress.active_files == 0
            assert progress.queued_files == 0
            assert progress.overall_progress_percent == 0.0
            assert progress.total_speed_bps == 0.0
            assert progress.overall_eta_seconds is None
        finally:
            manager.shutdown()

    def test_mixed_lifecycle_states_aggregation(self, tmp_path: Path) -> None:
        """Verify global progress across tasks in every lifecycle state."""
        manager = TaskManager(max_concurrent_downloads=4, allowed_roots=[tmp_path])
        try:
            now = time.time()
            # 1. Completed task (100%)
            t1 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=11111111111",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.COMPLETED,
                progress_percent=100.0,
                downloaded_bytes=10_000_000,
                total_bytes=10_000_000,
                speed_bps=0.0,
                created_at=now,
                updated_at=now,
            )

            # 2. Downloading task (50% progress, 2 MB/s)
            t2 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=22222222222",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.DOWNLOADING,
                progress_percent=50.0,
                downloaded_bytes=5_000_000,
                total_bytes=10_000_000,
                speed_bps=2_000_000.0,
                eta_seconds=5,
                created_at=now,
                updated_at=now,
            )

            # 3. Compressing MP3 task (99% progress, active)
            t3 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=33333333333",
                mode=DownloadMode.MP3,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B320,
                status=TaskStatus.COMPRESSING_MP3,
                progress_percent=99.0,
                downloaded_bytes=8_000_000,
                total_bytes=8_000_000,
                speed_bps=1_000_000.0,
                created_at=now,
                updated_at=now,
            )

            # 4. Queued task (0% progress)
            t4 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=44444444444",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.QUEUED,
                progress_percent=0.0,
                created_at=now,
                updated_at=now,
            )

            # 5. Failed task (error at 20%)
            t5 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=55555555555",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.ERROR,
                progress_percent=20.0,
                error_message="Video unavailable",
                created_at=now,
                updated_at=now,
            )

            # 6. Cancelled task (ignored in non-cancelled average)
            t6 = TaskProgress(
                task_id=str(uuid4()),
                url="https://www.youtube.com/watch?v=66666666666",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.CANCELLED,
                progress_percent=15.0,
                created_at=now,
                updated_at=now,
            )

            with manager._lock:
                for t in [t1, t2, t3, t4, t5, t6]:
                    manager._tasks[t.task_id] = t

            prog = manager.get_global_progress()

            assert prog.total_files == 6
            assert prog.completed_files == 1
            assert prog.failed_files == 1
            assert prog.active_files == 2  # t2 (downloading) + t3 (compressing_mp3)
            assert prog.queued_files == 1  # t4

            # Non-cancelled tasks are t1 (100) + t2 (50) + t3 (99) + t4 (0) + t5 (20) = 269 / 5 = 53.8%
            assert prog.overall_progress_percent == 53.8

            # Total speed sum of active workers: 2_000_000 + 1_000_000 = 3_000_000 bps
            assert prog.total_speed_bps == 3_000_000.0

            # Overall progress percent must be bounded in [0.0, 100.0]
            assert 0.0 <= prog.overall_progress_percent <= 100.0
        finally:
            manager.shutdown()

    def test_overall_progress_percent_clamping_and_bounds(self) -> None:
        """Ensure overall progress percentage is strictly clamped between 0.0 and 100.0."""
        manager = TaskManager(max_concurrent_downloads=2)
        try:
            now = time.time()
            # Scenario A: All cancelled tasks -> 0.0%
            cancelled_task = TaskProgress(
                task_id="canc-1",
                url="https://www.youtube.com/watch?v=11111111111",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.CANCELLED,
                progress_percent=50.0,
                created_at=now,
                updated_at=now,
            )
            with manager._lock:
                manager._tasks[cancelled_task.task_id] = cancelled_task

            prog = manager.get_global_progress()
            assert prog.overall_progress_percent == 0.0

            # Scenario B: All completed tasks -> 100.0%
            with manager._lock:
                manager._tasks.clear()
                for i in range(3):
                    tid = f"comp-{i}"
                    manager._tasks[tid] = TaskProgress(
                        task_id=tid,
                        url=f"https://www.youtube.com/watch?v={i:011d}",
                        mode=DownloadMode.VIDEO,
                        video_quality=VideoQuality.BEST,
                        audio_bitrate=AudioBitrate.B192,
                        status=TaskStatus.COMPLETED,
                        progress_percent=100.0,
                        created_at=now,
                        updated_at=now,
                    )

            prog = manager.get_global_progress()
            assert prog.overall_progress_percent == 100.0
            assert prog.completed_files == 3
            assert prog.active_files == 0
            assert prog.failed_files == 0
        finally:
            manager.shutdown()

    def test_concurrent_multithreaded_progress_updates(self) -> None:
        """Verify thread safety with concurrent worker threads mutating tasks simultaneously."""
        manager = TaskManager(max_concurrent_downloads=5)
        num_tasks = 20
        task_ids = [str(uuid4()) for _ in range(num_tasks)]
        now = time.time()

        for tid in task_ids:
            task = TaskProgress(
                task_id=tid,
                url=f"https://www.youtube.com/watch?v={tid[:11]}",
                mode=DownloadMode.VIDEO,
                video_quality=VideoQuality.BEST,
                audio_bitrate=AudioBitrate.B192,
                status=TaskStatus.QUEUED,
                progress_percent=0.0,
                created_at=now,
                updated_at=now,
            )
            with manager._lock:
                manager._tasks[tid] = task

        stop_event = threading.Event()
        errors = []

        def worker_updater(tid: str) -> None:
            """Simulates rapid updates from a download worker thread."""
            try:
                for pct in range(0, 101, 10):
                    if stop_event.is_set():
                        break
                    with manager._lock:
                        t = manager._tasks.get(tid)
                        if t:
                            t.progress_percent = float(pct)
                            t.status = TaskStatus.COMPLETED if pct == 100 else TaskStatus.DOWNLOADING
                            t.speed_bps = 500_000.0 if pct < 100 else 0.0
                    time.sleep(0.005)
            except Exception as exc:
                errors.append(exc)

        def reader_aggregator() -> None:
            """Continuously reads global progress during concurrent mutations."""
            try:
                while not stop_event.is_set():
                    gp = manager.get_global_progress()
                    assert 0.0 <= gp.overall_progress_percent <= 100.0
                    assert gp.total_files == num_tasks
                    assert gp.completed_files <= num_tasks
                    assert gp.active_files <= num_tasks
                    time.sleep(0.002)
            except Exception as exc:
                errors.append(exc)

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                reader_future = pool.submit(reader_aggregator)
                writer_futures = [pool.submit(worker_updater, tid) for tid in task_ids]

                for f in writer_futures:
                    f.result(timeout=5.0)

                stop_event.set()
                reader_future.result(timeout=2.0)

            assert len(errors) == 0

            final_prog = manager.get_global_progress()
            assert final_prog.total_files == num_tasks
            assert final_prog.completed_files == num_tasks
            assert final_prog.overall_progress_percent == 100.0
        finally:
            manager.shutdown()

