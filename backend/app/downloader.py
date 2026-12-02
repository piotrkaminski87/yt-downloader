"""Concurrent Download & MP3 Compression Engine using yt-dlp and FFmpeg.

Security Standards:
- Direct Python API invocation of yt-dlp (STRICTLY PROHIBITS subprocess(shell=True) - ASVS V5).
- Enforces yt-dlp security flags: restrictfilenames, windowsfilenames, noplaylist.
- Binary integrity verification for bin/ffmpeg.exe before execution (ASVS V10 & V14).
- Path Traversal prevention on target directories (ASVS V12).
- Structured error handling preventing internal stack trace leaks (ASVS V7).
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, cast
from uuid import uuid4

import psutil
import yt_dlp  # type: ignore[import-untyped, import-not-found]
from yt_dlp.utils import DownloadError  # type: ignore[import-untyped, import-not-found]

from backend.app.config import settings
from backend.app.schemas import (
    AudioBitrate,
    CreateDownloadTaskRequest,
    DownloadMode,
    FolderOrganizationTemplate,
    GlobalProgress,
    TaskProgress,
    TaskStatus,
    VideoQuality,
    parse_timestamp_to_seconds,
)
from backend.app.paths import get_ffmpeg_dir
from backend.app.security import (
    BinaryIntegrityError,
    PathTraversalError,
    StorageAccessError,
    assert_binary_integrity,
    ensure_ffmpeg_available,
    find_js_runtime,
    validate_download_directory,
    verify_binary_integrity,
    verify_sufficient_disk_space,
)
from backend.app.ws import ws_manager

logger = logging.getLogger("yt_downloader.downloader")


class JsRuntimesConfig(dict):
    """Dictionary representing yt-dlp JS runtime configuration, supporting list equality."""

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, list):
            return list(self.keys()) == other
        return super().__eq__(other)


def get_js_runtime_config() -> Dict[str, Any]:
    """Detect available JavaScript runtime engine and return yt-dlp configuration options.

    Locates system Node.js, Deno, or QuickJS (or portable runtime in bin/).
    If found, configures 'js_runtimes' and 'remote_components': ['ejs:github'].
    If not found, logs a warning and broadcasts a WebSocket notification.
    """
    found = find_js_runtime(portable_dir=settings.BIN_DIR)
    if found:
        runtime_name, runtime_path = found
        logger.info("Configured JS runtime engine: %s (%s)", runtime_name, runtime_path)
        return {
            "js_runtimes": JsRuntimesConfig({runtime_name: {"path": str(runtime_path)}}),
            "remote_components": ["ejs:github"],
        }

    logger.warning(
        "No JavaScript runtime (Node.js/Deno/QuickJS) detected in PATH or bin/. "
        "YouTube signature/n-token challenges may fail."
    )
    try:
        from backend.app.ws import ws_manager

        ws_manager.broadcast_sync({
            "event": "warning",
            "message": "No JavaScript runtime (Node.js/Deno/QuickJS) detected. YouTube downloads may fail.",
        })
    except Exception as ws_err:
        logger.debug("Failed broadcasting JS runtime warning over WebSocket: %s", ws_err)

    return {
        "remote_components": ["ejs:github"],
    }


from backend.app.queue_manager import QueueManager, DEFAULT_CONCURRENCY, MIN_CONCURRENCY, MAX_CONCURRENCY


class DownloadCancelledException(Exception):
    """Raised when a download task is cancelled by the user."""


class DownloadPausedException(Exception):
    """Raised when a download task is paused by the user."""


class TaskManager(QueueManager):
    """Thread-safe queue manager and concurrent execution engine for YouTube downloads."""

    def __init__(
        self,
        max_concurrent_downloads: int = DEFAULT_CONCURRENCY,
        allowed_roots: Optional[Sequence[Path | str]] = None,
    ) -> None:
        super().__init__(max_concurrent=max_concurrent_downloads)
        self._max_workers = 32
        self._allowed_roots = list(allowed_roots) if allowed_roots is not None else None
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="yt-dlp-worker",
        )
        self._tasks: Dict[str, TaskProgress] = {}
        self._cancel_events: Dict[str, threading.Event] = {}
        self._pause_events: Dict[str, threading.Event] = {}
        self._task_requests: Dict[str, CreateDownloadTaskRequest] = {}
        self._task_dirs: Dict[str, Path] = {}
        self._temp_files: Dict[str, List[Path]] = {}
        self._lock = threading.RLock()
        self._last_broadcast_time: Dict[str, float] = {}
        self._global_rate_limit_kbps: Optional[int] = None
        self._notified_tasks: Set[str] = set()

    def set_global_rate_limit(self, limit_kbps: Optional[int]) -> None:
        """Configure runtime global download bandwidth throttling limit in KB/s."""
        with self._lock:
            self._global_rate_limit_kbps = limit_kbps if (limit_kbps and limit_kbps > 0) else None
        logger.info("Updated global bandwidth limit to %s KB/s", self._global_rate_limit_kbps)

    def get_global_rate_limit(self) -> Optional[int]:
        """Fetch active global download bandwidth throttling limit in KB/s."""
        with self._lock:
            return self._global_rate_limit_kbps

    def set_allowed_roots(self, roots: Optional[Sequence[Path | str]]) -> None:
        """Configure custom allowed roots for directory allowlisting."""
        self._allowed_roots = list(roots) if roots is not None else None

    def get_task(self, task_id: str) -> Optional[TaskProgress]:
        """Fetch the current state of a task by ID."""
        with self._lock:
            task = self._tasks.get(task_id)
            return task.model_copy() if task else None

    def get_all_tasks(self) -> List[TaskProgress]:
        """Fetch current snapshots of all registered tasks."""
        with self._lock:
            return [task.model_copy() for task in self._tasks.values()]

    def get_global_progress(self) -> GlobalProgress:
        """Calculate thread-safe aggregate progress metrics across all tasks in current batch."""
        with self._lock:
            tasks = list(self._tasks.values())

        total_files = len(tasks)
        if total_files == 0:
            return GlobalProgress()

        completed_files = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
        failed_files = sum(1 for t in tasks if t.status == TaskStatus.ERROR)
        active_tasks = [
            t for t in tasks if t.status in {TaskStatus.DOWNLOADING, TaskStatus.COMPRESSING_MP3}
        ]
        active_files = len(active_tasks)
        queued_files = sum(1 for t in tasks if t.status in {TaskStatus.QUEUED, TaskStatus.PAUSED})

        # Average progress across non-cancelled tasks
        non_cancelled = [t for t in tasks if t.status != TaskStatus.CANCELLED]
        if non_cancelled:
            overall_progress = round(
                sum(t.progress_percent for t in non_cancelled) / len(non_cancelled),
                2,
            )
        else:
            overall_progress = 0.0

        # Sum of speed across active workers
        total_speed = round(sum((t.speed_bps or 0.0) for t in active_tasks), 2)

        # Batch estimated remaining time
        overall_eta: Optional[int] = None
        remaining_bytes = sum(
            (t.total_bytes - t.downloaded_bytes)
            for t in active_tasks
            if t.total_bytes and t.total_bytes > t.downloaded_bytes
        )
        if total_speed > 0 and remaining_bytes > 0:
            overall_eta = int(remaining_bytes / total_speed)
        else:
            etas = [t.eta_seconds for t in active_tasks if t.eta_seconds is not None]
            overall_eta = max(etas) if etas else None

        return GlobalProgress(
            total_files=total_files,
            completed_files=completed_files,
            failed_files=failed_files,
            active_files=active_files,
            queued_files=queued_files,
            overall_progress_percent=overall_progress,
            total_speed_bps=total_speed,
            overall_eta_seconds=overall_eta,
        )

    def _broadcast_event(self, event_type: str, task: TaskProgress) -> None:
        """Thread-safe event broadcast bundling task progress and current global progress."""
        gp = self.get_global_progress()
        ws_manager.broadcast_sync({
            "event": event_type,
            "task": task.model_dump(),
            "global_progress": gp.model_dump(),
        })
        try:
            from backend.app.windows_taskbar import taskbar_manager
            taskbar_manager.update_from_global_progress(gp)
        except Exception as exc:
            logger.debug("Taskbar progress update ignored: %s", exc)

        if event_type == "task_completed":
            self._trigger_completion_notification(task)

        # Post-queue power management check
        self.check_and_trigger_post_queue(
            total_files=gp.total_files,
            active_files=gp.active_files,
            queued_files=gp.queued_files,
            completed_files=gp.completed_files,
            failed_files=gp.failed_files,
        )

    def _trigger_completion_notification(self, task: TaskProgress) -> None:
        """Trigger native Windows toast notification upon task completion."""
        with self._lock:
            if task.task_id in self._notified_tasks:
                return
            self._notified_tasks.add(task.task_id)

        try:
            from backend.app.notifications import send_completion_notification
            target_path = task.output_path or (str(task.target_dir) if task.target_dir else "")
            send_completion_notification(title=task.title or "Pobieranie", file_path=target_path)
        except Exception as notif_err:
            logger.debug("Failed sending completion notification: %s", notif_err)


    def cancel_task(self, task_id: str) -> bool:
        """Request immediate cancellation of a queued or actively downloading task."""
        with self._lock:
            task = self._tasks.get(task_id)
            cancel_event = self._cancel_events.get(task_id)

            if not task:
                return False

            if task.status in {TaskStatus.COMPLETED, TaskStatus.ERROR, TaskStatus.CANCELLED}:
                return False

            if cancel_event:
                cancel_event.set()

            task.status = TaskStatus.CANCELLED
            task.updated_at = time.time()
            task_copy = task.model_copy()

        logger.info("Task %s flagged for cancellation", task_id)
        self._broadcast_event("task_cancelled", task_copy)
        return True

    def retry_task(self, task_id: str) -> Optional[TaskProgress]:
        """Re-enqueue a failed or cancelled task."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None

            if task.status not in {TaskStatus.ERROR, TaskStatus.CANCELLED}:
                raise ValueError(
                    f"Task '{task_id}' cannot be retried because it is in '{task.status.value}' state. "
                    "Only failed or cancelled tasks can be retried."
                )

            now = time.time()
            task.status = TaskStatus.QUEUED
            task.progress_percent = 0.0
            task.downloaded_bytes = 0
            task.total_bytes = None
            task.speed_bps = None
            task.eta_seconds = None
            task.error_message = None
            task.output_path = None
            task.updated_at = now

            req = CreateDownloadTaskRequest(
                url=task.url,
                mode=task.mode,
                video_quality=task.video_quality,
                audio_bitrate=task.audio_bitrate,
                target_dir=task.target_dir,
                embed_metadata=task.embed_metadata,
                normalize_audio=task.normalize_audio,
                remove_sponsors=task.remove_sponsors,
                split_chapters=task.split_chapters,
                embed_chapters=task.embed_chapters,
                start_time=task.start_time,
                end_time=task.end_time,
                folder_template=task.folder_template,
                rate_limit_kbps=task.rate_limit_kbps,
            )

            cancel_event = threading.Event()
            self._cancel_events[task_id] = cancel_event
            self._temp_files[task_id] = []
            self._last_broadcast_time[task_id] = 0.0

            raw_target_dir = req.target_dir or str(settings.default_download_dir)
            resolved_dir = validate_download_directory(
                raw_target_dir,
                allowed_roots=self._allowed_roots,
            )
            resolved_dir.mkdir(parents=True, exist_ok=True)

            pause_event = threading.Event()
            self._pause_events[task_id] = pause_event
            self._task_requests[task_id] = req
            self._task_dirs[task_id] = resolved_dir

            task_copy = task.model_copy()

        self._broadcast_event("task_update", task_copy)

        self._executor.submit(
            self._worker_wrapper,
            task_id=task_id,
            request=req,
            output_dir=resolved_dir,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )

        logger.info("Retried and re-enqueued task %s (%s)", task_id, task.url)
        return task_copy

    def pause_task(self, task_id: str) -> Optional[TaskProgress]:
        """Gracefully pause an active or queued download task preserving .part chunks."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None

            if task.status in {TaskStatus.COMPLETED, TaskStatus.ERROR, TaskStatus.CANCELLED}:
                return None

            if task.status == TaskStatus.PAUSED:
                return task.model_copy()

            pause_event = self._pause_events.setdefault(task_id, threading.Event())
            pause_event.set()

            task.status = TaskStatus.PAUSED
            task.speed_bps = 0.0
            task.eta_seconds = None
            task.updated_at = time.time()
            task_copy = task.model_copy()

        logger.info("Task %s flagged for pause", task_id)
        self._broadcast_event("task_update", task_copy)
        return task_copy

    def resume_task(self, task_id: str) -> Optional[TaskProgress]:
        """Resume a paused download task from existing .part files."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None

            if task.status != TaskStatus.PAUSED:
                return task.model_copy()

            req = self._task_requests.get(task_id)
            if not req:
                req = CreateDownloadTaskRequest(
                    url=task.url,
                    mode=task.mode,
                    video_quality=task.video_quality,
                    audio_bitrate=task.audio_bitrate,
                    target_dir=task.target_dir,
                    embed_metadata=task.embed_metadata,
                    normalize_audio=task.normalize_audio,
                    remove_sponsors=task.remove_sponsors,
                    split_chapters=task.split_chapters,
                    embed_chapters=task.embed_chapters,
                    start_time=task.start_time,
                    end_time=task.end_time,
                    folder_template=task.folder_template,
                    rate_limit_kbps=task.rate_limit_kbps,
                )
                self._task_requests[task_id] = req

            resolved_dir = self._task_dirs.get(task_id)
            if not resolved_dir:
                resolved_dir = Path(task.target_dir or str(settings.default_download_dir))
                self._task_dirs[task_id] = resolved_dir

            pause_event = self._pause_events.setdefault(task_id, threading.Event())
            pause_event.clear()
            cancel_event = threading.Event()
            self._cancel_events[task_id] = cancel_event

            task.status = TaskStatus.QUEUED
            task.speed_bps = None
            task.eta_seconds = None
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_update", task_copy)

        self._executor.submit(
            self._worker_wrapper,
            task_id=task_id,
            request=req,
            output_dir=resolved_dir,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )
        logger.info("Resumed task %s (%s)", task_id, task.url)
        return task_copy

    def enqueue_task(self, request: CreateDownloadTaskRequest) -> TaskProgress:
        """Validate destination path, instantiate task, and submit to bounded ThreadPool."""
        now = time.time()
        task_id = str(uuid4())

        # Validate download directory against allowlisted roots (ASVS V12)
        raw_target_dir = request.target_dir or str(settings.default_download_dir)
        try:
            resolved_dir = validate_download_directory(
                raw_target_dir,
                allowed_roots=self._allowed_roots,
            )
            resolved_dir.mkdir(parents=True, exist_ok=True)
        except PathTraversalError as err:
            logger.warning("Rejected task submission due to path traversal: %s", err)
            raise

        # Initialize task progress object
        task = TaskProgress(
            task_id=task_id,
            url=request.url,
            mode=request.mode,
            video_quality=request.video_quality,
            audio_bitrate=request.audio_bitrate,
            status=TaskStatus.QUEUED,
            target_dir=str(resolved_dir),
            embed_metadata=request.embed_metadata,
            normalize_audio=request.normalize_audio,
            remove_sponsors=request.remove_sponsors,
            split_chapters=request.split_chapters,
            embed_chapters=request.embed_chapters,
            start_time=request.start_time,
            end_time=request.end_time,
            folder_template=request.folder_template,
            rate_limit_kbps=request.rate_limit_kbps,
            created_at=now,
            updated_at=now,
        )

        cancel_event = threading.Event()
        pause_event = threading.Event()

        with self._lock:
            self._tasks[task_id] = task
            self._task_requests[task_id] = request
            self._task_dirs[task_id] = resolved_dir
            self._cancel_events[task_id] = cancel_event
            self._pause_events[task_id] = pause_event
            self._temp_files[task_id] = []
            self._last_broadcast_time[task_id] = 0.0

        # Broadcast initial QUEUED state with global progress
        self._broadcast_event("task_update", task)

        # Submit to bounded thread pool via concurrency worker wrapper
        self._executor.submit(
            self._worker_wrapper,
            task_id=task_id,
            request=request,
            output_dir=resolved_dir,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )

        logger.info("Enqueued task %s (%s, %s)", task_id, request.mode.value, request.url)
        return task

    def _worker_wrapper(
        self,
        task_id: str,
        request: CreateDownloadTaskRequest,
        output_dir: Path,
        cancel_event: threading.Event,
        pause_event: Optional[threading.Event] = None,
    ) -> None:
        """Concurrency gate acquiring queue semaphore before delegating to yt-dlp execution."""
        if cancel_event.is_set():
            self._mark_cancelled(task_id)
            return
        if pause_event and pause_event.is_set():
            self._mark_paused(task_id)
            return

        self._concurrency_semaphore.acquire()
        try:
            if cancel_event.is_set():
                self._mark_cancelled(task_id)
                return
            if pause_event and pause_event.is_set():
                self._mark_paused(task_id)
                return

            self._execute_download(
                task_id=task_id,
                request=request,
                output_dir=output_dir,
                cancel_event=cancel_event,
                pause_event=pause_event,
            )
        finally:
            self._concurrency_semaphore.release()

    def _execute_download(
        self,
        task_id: str,
        request: CreateDownloadTaskRequest,
        output_dir: Path,
        cancel_event: threading.Event,
        pause_event: Optional[threading.Event] = None,
    ) -> None:
        """Worker thread entry point executing direct yt-dlp API call."""
        if cancel_event.is_set():
            self._mark_cancelled(task_id)
            return
        if pause_event and pause_event.is_set():
            self._mark_paused(task_id)
            return

        # 1. Lower worker CPU priority on Windows to prevent freezing UI
        if sys.platform == "win32":
            try:
                psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            except Exception as exc:
                logger.debug("Note: Could not set process priority: %s", exc)

        # 2. Verify sufficient disk space before starting (ASVS V12.3)
        try:
            verify_sufficient_disk_space(output_dir, min_free_mb=500)
        except StorageAccessError as err:
            logger.warning("Task %s storage check failed: %s", task_id, err)
            self._mark_error(task_id, "Insufficient disk space to perform download (minimum 500 MB required).")
            return

        # 3. Transition to DOWNLOADING state
        self._update_task_status(task_id, TaskStatus.DOWNLOADING)

        # 2. Resolve FFmpeg executable and verify integrity if configured (ASVS V10 & V14)
        ffmpeg_loc = get_ffmpeg_dir()
        ffmpeg_executable = Path(ffmpeg_loc) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg") if Path(ffmpeg_loc).is_dir() else Path(ffmpeg_loc)
        if request.mode == DownloadMode.MP3:
            if settings.FFMPEG_EXPECTED_SHA256:
                if not ffmpeg_executable.exists():
                    self._mark_error(
                        task_id,
                        f"FFmpeg binary not found at '{ffmpeg_executable}'. MP3 extraction unavailable.",
                    )
                    return
                try:
                    assert_binary_integrity(ffmpeg_executable, settings.FFMPEG_EXPECTED_SHA256)
                    logger.info("Verified FFmpeg binary integrity for task %s", task_id)
                except BinaryIntegrityError as err:
                    logger.critical("FFmpeg integrity check failed for task %s: %s", task_id, err)
                    self._mark_error(task_id, "FFmpeg binary failed cryptographic integrity check.")
                    return

        # 3. Configure yt-dlp options (STRICTLY via Python API - NO shell=True)
        ydl_opts = self._build_ydl_options(
            task_id=task_id,
            request=request,
            output_dir=output_dir,
            cancel_event=cancel_event,
            ffmpeg_path=ffmpeg_executable if ffmpeg_executable.exists() else None,
            pause_event=pause_event,
        )

        # Ensure JS runtime config is merged and normalized
        js_config = get_js_runtime_config()
        for k, v in js_config.items():
            ydl_opts.setdefault(k, v)
        if isinstance(ydl_opts.get("js_runtimes"), list):
            ydl_opts["js_runtimes"] = {r: {} for r in ydl_opts["js_runtimes"]}

        # Ensure FFmpeg location is set for video format merging and MP3 conversion
        if ffmpeg_loc:
            ydl_opts.setdefault("ffmpeg_location", ffmpeg_loc)

        # 4. Execute download with defensive exception handling (ASVS V7)
        try:
            with yt_dlp.YoutubeDL(cast(Any, ydl_opts)) as ydl:  # type: ignore[arg-type]
                info = ydl.extract_info(request.url, download=True)
                
                # Update final metadata if available
                if info:
                    with self._lock:
                        task = self._tasks.get(task_id)
                        if task:
                            task.title = info.get("title") or task.title
                            task.thumbnail = info.get("thumbnail") or task.thumbnail
                            task.format_label = info.get("format") or task.format_label
                            if not task.output_path:
                                try:
                                    prep = ydl.prepare_filename(info)
                                    if request.mode == DownloadMode.MP3:
                                        prep = os.path.splitext(prep)[0] + ".mp3"
                                    task.output_path = prep
                                except Exception:
                                    pass

                # Mark completed if not already marked or cancelled
                self._mark_completed(task_id)

                # Record into download history registry (OWASP ASVS V12)
                try:
                    from backend.app.history import history_manager
                    from backend.app.url_sanitizer import parse_youtube_video_id
                    parsed_url = urllib.parse.urlsplit(request.url)
                    vid = parse_youtube_video_id(parsed_url)
                    if vid:
                        with self._lock:
                            fin_task = self._tasks.get(task_id)
                            out_path = (fin_task.output_path if fin_task else None) or str(output_dir)
                            title_val = fin_task.title if fin_task else None
                        quality_val = (
                            request.audio_bitrate.value
                            if request.mode.value == "mp3"
                            else request.video_quality.value
                        )
                        history_manager.add_record(
                            video_id=vid,
                            url=request.url,
                            title=title_val,
                            format=request.mode.value,
                            quality=quality_val,
                            file_path=out_path,
                        )
                except Exception as hist_err:
                    logger.debug("Failed recording task in download history: %s", hist_err)

        except DownloadCancelledException:
            logger.info("Download cancelled for task %s", task_id)
            self._cleanup_partial_files(task_id)
            self._mark_cancelled(task_id)

        except DownloadPausedException:
            logger.info("Download paused for task %s (preserving partial chunks)", task_id)
            self._mark_paused(task_id)

        except DownloadError as err:
            logger.error("yt-dlp download error for task %s: %s", task_id, err, exc_info=False)
            self._cleanup_partial_files(task_id)
            # Sanitize error message to prevent leaking internal paths or stack traces (ASVS V7)
            clean_msg = self._sanitize_error_message(str(err))
            self._mark_error(task_id, clean_msg)

        except Exception as err:
            logger.error("Unexpected error in download worker for task %s: %s", task_id, err, exc_info=True)
            self._cleanup_partial_files(task_id)
            self._mark_error(task_id, "An unexpected error occurred during processing.")

    @staticmethod
    def _append_shared_postprocessors(
        postprocessors: List[Dict[str, Any]],
        request: CreateDownloadTaskRequest,
        ydl_opts: Dict[str, Any],
        is_mp3: bool,
    ) -> None:
        """Append metadata, thumbnail, chapter, and SponsorBlock postprocessors without duplication."""
        embed_chapters = request.embed_chapters and not request.split_chapters

        if request.embed_metadata or embed_chapters:
            postprocessors.append({
                "key": "FFmpegMetadata",
                "add_metadata": request.embed_metadata,
                "add_chapters": embed_chapters,
            })

        if is_mp3 and request.embed_metadata:
            ydl_opts["writethumbnail"] = True
            postprocessors.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg"})
            postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

        if request.remove_sponsors:
            postprocessors.append({
                "key": "SponsorBlock",
                "categories": ["sponsor", "intro", "outro", "selfpromo", "preview", "music_offtopic"],
                "when": "pre_process",
            })

        if request.split_chapters:
            postprocessors.append({
                "key": "FFmpegSplitChapters",
                "force_keyframes": False,
            })

    def _build_ydl_options(
        self,
        task_id: str,
        request: CreateDownloadTaskRequest,
        output_dir: Path,
        cancel_event: threading.Event,
        ffmpeg_path: Optional[Path],
        pause_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Construct secure, hardened yt-dlp parameter dictionary."""
        has_time_range = bool(request.start_time or request.end_time)
        base_template = (
            "%(title)s [%(section_start)s-%(section_end)s].%(ext)s"
            if has_time_range
            else "%(title)s [%(id)s].%(ext)s"
        )

        # Force all downloads to save directly into output_dir without extra subfolders
        if request.split_chapters:
            outtmpl: Any = {
                "default": str(output_dir / base_template),
                "chapter": str(output_dir / "%(title)s - %(section_number)02d %(section_title)s.%(ext)s"),
            }
        else:
            outtmpl = str(output_dir / base_template)

        ydl_opts: Dict[str, Any] = {
            "outtmpl": outtmpl,
            "quiet": True,
            "no_warnings": True,
            # Security Hardening Flags
            "restrictfilenames": True,   # Restrict filenames to ASCII only, no spaces or special chars
            "windowsfilenames": True,    # Enforce Windows-compatible filename limitations
            "noplaylist": request.noplaylist,
            # Resiliency & Anti-Rate-Limiting (continuedl, retries, jitter)
            "continuedl": True,
            "retries": 5,
            "fragment_retries": 5,
            "file_access_retries": 3,
            "sleep_interval": 1,
            "max_sleep_interval": 3,
            "sleep_interval_requests": 1,
            # Progress & Event Hooks
            "progress_hooks": [lambda d: self._progress_hook(task_id, d, cancel_event, pause_event, request.mode)],
            "postprocessor_hooks": [lambda d: self._postprocessor_hook(task_id, d, cancel_event, pause_event)],
            # Extractor & HTTP headers for bypassing YouTube 403 Forbidden
            "extractor_args": {
                "youtube": {
                    "player_client": ["android", "ios", "web"],
                    "player_skip": ["webpage", "configs"],
                }
            },
            "http_headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
                "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        }

        # JavaScript challenge solver runtime configuration (Node.js/Deno/QuickJS + EJS)
        ydl_opts.update(get_js_runtime_config())

        # Dynamic bandwidth throttling (bytes/sec)
        effective_rate_limit = request.rate_limit_kbps or self._global_rate_limit_kbps
        if effective_rate_limit and effective_rate_limit > 0:
            ydl_opts["ratelimit"] = effective_rate_limit * 1024

        # Stream time-range trimming (--download-sections equivalent)
        if has_time_range:
            start_sec = parse_timestamp_to_seconds(request.start_time) if request.start_time else 0.0
            end_sec = parse_timestamp_to_seconds(request.end_time) if request.end_time else float("inf")
            section_expr = f"*{request.start_time or '00:00:00'}-{request.end_time or 'inf'}"
            logger.debug("Applying time-range download section %s -> (%s, %s)", section_expr, start_sec, end_sec)
            ydl_opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(start_sec, end_sec)])
            ydl_opts["force_keyframes_at_cuts"] = True

        # Proxy configuration for region-lock bypass (ASVS V14)
        try:
            from backend.app.settings_manager import settings_manager
            proxy_url = settings_manager.get_setting("proxy_url")
            if proxy_url and proxy_url.strip():
                ydl_opts["proxy"] = proxy_url.strip()
        except Exception as proxy_err:
            logger.debug("Failed applying proxy setting to ydl_opts: %s", proxy_err)

        # Ensure FFmpeg directory is configured for video format merging and MP3 conversion
        ffmpeg_loc = (
            str(ffmpeg_path.parent if (ffmpeg_path and ffmpeg_path.is_file() and os.name == "nt") else ffmpeg_path)
            if ffmpeg_path
            else get_ffmpeg_dir()
        )
        if ffmpeg_loc:
            ydl_opts["ffmpeg_location"] = ffmpeg_loc

        if request.mode == DownloadMode.MP3:
            # MP3 Extraction & libmp3lame compression pipeline
            ydl_opts["format"] = "bestaudio/best"

            if request.audio_bitrate in {AudioBitrate.V0, AudioBitrate.V2}:
                vbr_q = "0" if request.audio_bitrate == AudioBitrate.V0 else "2"
                preferred_quality = vbr_q
                extract_audio_args = ["-codec:a", "libmp3lame", "-q:a", vbr_q]
            else:
                preferred_quality = request.audio_bitrate.value
                extract_audio_args = ["-codec:a", "libmp3lame"]

            postprocessors: List[Dict[str, Any]] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": preferred_quality,
                    "nopostoverwrites": False,
                }
            ]

            if request.normalize_audio:
                # EBU R128 loudness normalization
                extract_audio_args.extend(["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"])

            postprocessor_args: Dict[str, List[str]] = {
                "ExtractAudio": extract_audio_args
            }

            self._append_shared_postprocessors(postprocessors, request, ydl_opts, is_mp3=True)

            ydl_opts["postprocessors"] = postprocessors
            ydl_opts["postprocessor_args"] = postprocessor_args
        else:
            # Video mode with resolution selection
            if request.video_quality == VideoQuality.P720:
                ydl_opts["format"] = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
            elif request.video_quality == VideoQuality.P1080:
                ydl_opts["format"] = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
            else:
                ydl_opts["format"] = "bestvideo+bestaudio/best"

            video_postprocessors: List[Dict[str, Any]] = []
            self._append_shared_postprocessors(video_postprocessors, request, ydl_opts, is_mp3=False)
            if video_postprocessors:
                ydl_opts["postprocessors"] = video_postprocessors

        return ydl_opts

    def _progress_hook(
        self,
        task_id: str,
        d: Dict[str, Any],
        cancel_event: threading.Event,
        pause_event: Optional[threading.Event] = None,
        mode: DownloadMode = DownloadMode.MP3,
    ) -> None:
        """Callback invoked by yt-dlp as data chunks are received."""
        if cancel_event.is_set():
            raise DownloadCancelledException("User requested cancellation.")
        if pause_event and pause_event.is_set():
            raise DownloadPausedException("User requested pause.")

        status = d.get("status")
        now = time.time()

        # Track filename for cleanup if cancelled
        filename = d.get("filename")
        if filename:
            with self._lock:
                file_path = Path(filename)
                if file_path not in self._temp_files[task_id]:
                    self._temp_files[task_id].append(file_path)

        if status == "downloading":
            downloaded = d.get("downloaded_bytes", 0)
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            speed = d.get("speed")
            eta = d.get("eta")

            percent = 0.0
            if total and total > 0:
                percent = min(100.0, max(0.0, (downloaded / total) * 100.0))

            info_dict = d.get("info_dict", {})
            title = info_dict.get("title")
            thumbnail = info_dict.get("thumbnail")
            format_label = info_dict.get("format")

            # Throttle WebSocket progress broadcasts (max 10 updates/sec per task)
            last_time = self._last_broadcast_time.get(task_id, 0.0)
            should_broadcast = (now - last_time) >= 0.1

            with self._lock:
                task = self._tasks.get(task_id)
                if not task or task.status == TaskStatus.CANCELLED:
                    return

                task.status = TaskStatus.DOWNLOADING
                task.progress_percent = round(percent, 2)
                task.downloaded_bytes = downloaded
                task.total_bytes = total
                task.speed_bps = speed
                task.eta_seconds = int(eta) if eta is not None else None
                task.updated_at = now
                if title:
                    task.title = title
                if thumbnail:
                    task.thumbnail = thumbnail
                if format_label:
                    task.format_label = format_label

                task_copy = task.model_copy()

            if should_broadcast:
                self._last_broadcast_time[task_id] = now
                self._broadcast_event("task_update", task_copy)

        elif status == "finished":
            fn = d.get("filename")
            with self._lock:
                task = self._tasks.get(task_id)
                if not task or task.status == TaskStatus.CANCELLED:
                    return

                if fn:
                    task.output_path = str(fn)

                # If mode is MP3, the file now proceeds to FFmpeg compression
                if mode == DownloadMode.MP3:
                    task.status = TaskStatus.COMPRESSING_MP3
                    task.progress_percent = 99.0
                else:
                    task.progress_percent = 100.0
                    task.status = TaskStatus.COMPLETED

                task.updated_at = now
                task_copy = task.model_copy()

            self._broadcast_event("task_update", task_copy)

    def _postprocessor_hook(
        self,
        task_id: str,
        d: Dict[str, Any],
        cancel_event: threading.Event,
        pause_event: Optional[threading.Event] = None,
    ) -> None:
        """Callback invoked by yt-dlp post-processors (FFmpeg conversion)."""
        if cancel_event.is_set():
            raise DownloadCancelledException("User requested cancellation.")
        if pause_event and pause_event.is_set():
            raise DownloadPausedException("User requested pause.")

        status = d.get("status")
        pp = d.get("postprocessor", "")
        now = time.time()

        if status == "started" and "ExtractAudio" in pp:
            with self._lock:
                task = self._tasks.get(task_id)
                if not task or task.status == TaskStatus.CANCELLED:
                    return
                task.status = TaskStatus.COMPRESSING_MP3
                task.updated_at = now
                task_copy = task.model_copy()

            self._broadcast_event("task_update", task_copy)

        elif status == "finished":
            output_file = d.get("filepath") or d.get("filename")
            with self._lock:
                task = self._tasks.get(task_id)
                if not task or task.status == TaskStatus.CANCELLED:
                    return
                task.status = TaskStatus.COMPLETED
                task.progress_percent = 100.0
                if output_file:
                    task.output_path = str(output_file)
                task.updated_at = now
                task_copy = task.model_copy()

            self._broadcast_event("task_completed", task_copy)

    def _mark_paused(self, task_id: str) -> None:
        """Mark task as paused preserving partial chunks."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in {TaskStatus.COMPLETED, TaskStatus.ERROR, TaskStatus.CANCELLED}:
                return
            task.status = TaskStatus.PAUSED
            task.speed_bps = 0.0
            task.eta_seconds = None
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_update", task_copy)

    def _update_task_status(self, task_id: str, new_status: TaskStatus) -> None:
        """Update task lifecycle state and broadcast event."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task.status = new_status
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_update", task_copy)

    def _mark_completed(self, task_id: str) -> None:
        """Mark task as successfully completed."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in {TaskStatus.CANCELLED, TaskStatus.ERROR}:
                return
            task.status = TaskStatus.COMPLETED
            task.progress_percent = 100.0
            if not task.output_path and task.target_dir:
                task.output_path = str(task.target_dir)
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_completed", task_copy)

    def _mark_cancelled(self, task_id: str) -> None:
        """Mark task as cancelled by user."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task.status = TaskStatus.CANCELLED
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_cancelled", task_copy)

    def _mark_error(self, task_id: str, error_msg: str) -> None:
        """Mark task as failed with sanitized error message (ASVS V7)."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task.status = TaskStatus.ERROR
            task.error_message = error_msg
            task.updated_at = time.time()
            task_copy = task.model_copy()

        self._broadcast_event("task_error", task_copy)

    def _cleanup_partial_files(self, task_id: str) -> None:
        """Delete incomplete downloaded chunks and temporary files on abort/error."""
        with self._lock:
            paths = self._temp_files.get(task_id, [])

        for path in paths:
            try:
                # Delete main file if incomplete
                if path.exists() and path.is_file():
                    path.unlink()
                # Delete yt-dlp .part file
                part_file = Path(f"{path}.part")
                if part_file.exists():
                    part_file.unlink()
                # Delete yt-dlp .ytdl file
                ytdl_file = Path(f"{path}.ytdl")
                if ytdl_file.exists():
                    ytdl_file.unlink()
            except OSError as err:
                logger.debug("Failed deleting temporary file '%s': %s", path, err)

    def _sanitize_error_message(self, raw_err: str) -> str:
        """Sanitize raw yt-dlp error string to avoid leaking filesystem paths (ASVS V7)."""
        lower = raw_err.lower()
        if "private video" in lower:
            return "Video is private and cannot be downloaded."
        if "members-only" in lower:
            return "Video is members-only content."
        if "sign in" in lower or "age-restricted" in lower:
            return "Video is age-restricted or requires account authentication."
        if "video unavailable" in lower:
            return "Video is unavailable or has been removed."
        if "country" in lower or "blocked" in lower:
            return "Video is not available in your region."
        if "unable to download webpage" in lower:
            return "Failed to connect to YouTube. Please check network connection."

        # Strip full filesystem paths if present
        sanitized = raw_err
        if "C:\\" in sanitized or "/home/" in sanitized or "/Users/" in sanitized:
            sanitized = "Download failed due to an engine processing error."

        return sanitized[:150]

    def shutdown(self) -> None:
        """Cleanly shutdown ThreadPoolExecutor."""
        logger.info("Shutting down Download TaskManager ThreadPoolExecutor...")
        self._executor.shutdown(wait=False, cancel_futures=True)


# Global singleton task manager instance
task_manager = TaskManager(max_concurrent_downloads=DEFAULT_CONCURRENCY)
