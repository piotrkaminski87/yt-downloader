"""Native Windows Taskbar Progress Bar Integration (ITaskbarList3).

Interfaces with Windows COM Shell API (ITaskbarList3) via comtypes / ctypes
to reflect real-time batch download progress and error highlights on the
Windows taskbar icon (OWASP ASVS & Windows UI Guidelines).

States:
- TBPF_NOPROGRESS (0): Idle or completed without errors.
- TBPF_INDETERMINATE (1): Pulsing green when initializing.
- TBPF_NORMAL (2): Green progress bar reflecting batch completion percent.
- TBPF_ERROR (4): Red progress bar indicating failed downloads in batch.
- TBPF_PAUSED (8): Yellow progress bar.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from typing import Any, Optional

logger = logging.getLogger("yt_downloader.taskbar")

# Windows Taskbar Progress Flags (TBPFLAG)
TBPF_NOPROGRESS = 0x00000000
TBPF_INDETERMINATE = 0x00000001
TBPF_NORMAL = 0x00000002
TBPF_ERROR = 0x00000004
TBPF_PAUSED = 0x00000008

# Check for Windows platform and comtypes
HAS_COM = sys.platform == "win32"

if HAS_COM:
    try:
        import comtypes
        import comtypes.client
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from ctypes import c_int, c_ulonglong, c_void_p

        CLSID_TaskbarList = GUID("{56FDF344-FD6D-11D0-958A-006097C9A090}")
        IID_ITaskbarList = GUID("{56FDF342-FD6D-11D0-958A-006097C9A090}")
        IID_ITaskbarList2 = GUID("{602D4995-B13A-429B-A66E-1935E44F4317}")
        IID_ITaskbarList3 = GUID("{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}")

        class ITaskbarList(IUnknown):
            _iid_ = IID_ITaskbarList
            _methods_ = [
                COMMETHOD([], HRESULT, "HrInit"),
                COMMETHOD([], HRESULT, "AddTab", (["in"], c_void_p, "hwnd")),
                COMMETHOD([], HRESULT, "DeleteTab", (["in"], c_void_p, "hwnd")),
                COMMETHOD([], HRESULT, "ActivateTab", (["in"], c_void_p, "hwnd")),
                COMMETHOD([], HRESULT, "SetActiveAlt", (["in"], c_void_p, "hwnd")),
            ]

        class ITaskbarList2(ITaskbarList):
            _iid_ = IID_ITaskbarList2
            _methods_ = [
                COMMETHOD(
                    [],
                    HRESULT,
                    "MarkFullscreenWindow",
                    (["in"], c_void_p, "hwnd"),
                    (["in"], c_int, "fFullscreen"),
                ),
            ]

        class ITaskbarList3(ITaskbarList2):
            _iid_ = IID_ITaskbarList3
            _methods_ = [
                COMMETHOD(
                    [],
                    HRESULT,
                    "SetProgressValue",
                    (["in"], c_void_p, "hwnd"),
                    (["in"], c_ulonglong, "ullCompleted"),
                    (["in"], c_ulonglong, "ullTotal"),
                ),
                COMMETHOD(
                    [],
                    HRESULT,
                    "SetProgressState",
                    (["in"], c_void_p, "hwnd"),
                    (["in"], c_int, "tbpFlags"),
                ),
            ]
    except Exception as exc:
        logger.warning("Failed importing comtypes for taskbar integration: %s", exc)
        HAS_COM = False


class WindowsTaskbarManager:
    """Manages Windows Taskbar progress indication for the desktop application."""

    def __init__(self, hwnd: Optional[int] = None) -> None:
        self._hwnd: Optional[int] = hwnd
        self._pywebview_window: Any = None
        self._lock = threading.RLock()
        self._tls = threading.local()
        self._current_state: int = TBPF_NOPROGRESS
        self._current_value: int = 0
        self._error_reset_timer: Optional[threading.Timer] = None
        self._last_batch_had_error: bool = False

    def set_hwnd(self, hwnd: Optional[int]) -> None:
        """Explicitly set or update the target native Win32 window handle."""
        with self._lock:
            self._hwnd = hwnd
            logger.debug("TaskbarManager HWND registered: %s", hwnd)

    def bind_pywebview_window(self, window: Any) -> None:
        """Bind active pywebview window instance and attempt HWND resolution."""
        with self._lock:
            self._pywebview_window = window
            self._resolve_hwnd()

    def _resolve_hwnd(self) -> Optional[int]:
        """Resolve HWND from pywebview window handle or Win32 title search."""
        if self._hwnd and self._hwnd != 0:
            return self._hwnd

        if not HAS_COM:
            return None

        # 1. Inspect pywebview native handle if available
        if self._pywebview_window is not None:
            if hasattr(self._pywebview_window, "native"):
                native = self._pywebview_window.native
                # WinForms Form.Handle
                if hasattr(native, "Handle"):
                    try:
                        handle_val = int(native.Handle)
                        if handle_val != 0:
                            self._hwnd = handle_val
                            return self._hwnd
                    except Exception as exc:
                        logger.debug("Native handle lookup note: %s", exc)

            # 2. Search by window title via User32 FindWindowW
            if hasattr(self._pywebview_window, "title") and self._pywebview_window.title:
                try:
                    user32 = ctypes.windll.user32
                    found_hwnd = user32.FindWindowW(None, str(self._pywebview_window.title))
                    if found_hwnd and found_hwnd != 0:
                        self._hwnd = found_hwnd
                        return self._hwnd
                except Exception as exc:
                    logger.debug("FindWindowW lookup failed: %s", exc)

        return self._hwnd

    def _get_thread_taskbar(self) -> Optional[Any]:
        """Retrieve thread-local ITaskbarList3 COM instance with CoInitialize."""
        if not HAS_COM:
            return None

        if not hasattr(self._tls, "taskbar"):
            try:
                import comtypes
                import comtypes.client

                comtypes.CoInitialize()
                self._tls.taskbar = comtypes.client.CreateObject(
                    CLSID_TaskbarList, interface=ITaskbarList3
                )
            except Exception as exc:
                logger.debug("Failed initializing Taskbar COM on thread: %s", exc)
                self._tls.taskbar = None

        return getattr(self._tls, "taskbar", None)

    def set_state(self, state: int) -> None:
        """Set Windows taskbar progress state flags (e.g. TBPF_NORMAL, TBPF_ERROR)."""
        with self._lock:
            self._current_state = state
            hwnd = self._resolve_hwnd()
            if not hwnd:
                return

            taskbar = self._get_thread_taskbar()
            if taskbar is None:
                return

            try:
                taskbar.SetProgressState(hwnd, state)
            except Exception as exc:
                logger.debug("SetProgressState failed on hwnd %s: %s", hwnd, exc)

    def set_value(self, completed: int, total: int = 100) -> None:
        """Update Windows taskbar progress completion value."""
        with self._lock:
            self._current_value = completed
            hwnd = self._resolve_hwnd()
            if not hwnd:
                return

            taskbar = self._get_thread_taskbar()
            if taskbar is None:
                return

            try:
                taskbar.SetProgressValue(hwnd, max(0, completed), max(1, total))
            except Exception as exc:
                logger.debug("SetProgressValue failed on hwnd %s: %s", hwnd, exc)

    def clear(self) -> None:
        """Clear taskbar progress state and remove progress indicator."""
        with self._lock:
            if self._error_reset_timer:
                self._error_reset_timer.cancel()
                self._error_reset_timer = None
            self.set_state(TBPF_NOPROGRESS)
            self._current_value = 0

    def update_progress(
        self,
        overall_progress_percent: float,
        active_files: int,
        failed_files: int,
        queued_files: int = 0,
    ) -> None:
        """Update taskbar state based on batch progress metrics."""
        with self._lock:
            is_active = (active_files > 0) or (queued_files > 0)

            if is_active:
                # Cancel pending error clear timer if a new or continuing batch is running
                if self._error_reset_timer:
                    self._error_reset_timer.cancel()
                    self._error_reset_timer = None

                # Batch in progress -> Normal Green bar
                if self._current_state != TBPF_NORMAL:
                    self.set_state(TBPF_NORMAL)

                percent_val = int(round(overall_progress_percent))
                percent_val = max(0, min(100, percent_val))
                self.set_value(percent_val, 100)

            else:
                # Batch finished or idle
                if failed_files > 0:
                    # Flash red error bar upon failure completion
                    self.set_state(TBPF_ERROR)
                    self.set_value(100, 100)

                    # Schedule reset to NOPROGRESS after 5-second timeout
                    if not self._error_reset_timer:
                        timer = threading.Timer(5.0, self._on_error_timeout)
                        timer.daemon = True
                        self._error_reset_timer = timer
                        timer.start()
                else:
                    # Successfully completed or queue emptied without errors -> clear bar
                    self.clear()

    def update_from_global_progress(self, global_progress: Any) -> None:
        """Convenience adapter consuming GlobalProgress schema object."""
        if global_progress is None:
            self.clear()
            return

        pct = getattr(global_progress, "overall_progress_percent", 0.0)
        active = getattr(global_progress, "active_files", 0)
        failed = getattr(global_progress, "failed_files", 0)
        queued = getattr(global_progress, "queued_files", 0)

        self.update_progress(
            overall_progress_percent=pct,
            active_files=active,
            failed_files=failed,
            queued_files=queued,
        )

    def _on_error_timeout(self) -> None:
        """Callback invoked when error highlight timeout expires."""
        with self._lock:
            self._error_reset_timer = None
            self.clear()


# Global singleton taskbar manager instance
taskbar_manager = WindowsTaskbarManager()
