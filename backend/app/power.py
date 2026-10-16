"""Windows Power Management and Post-Queue System Execution.

Provides automatic post-completion actions:
- Quit Application ("Zamknij aplikację")
- Sleep PC ("Uśpij komputer" via powrprof.dll SetSuspendState)
- Shutdown PC ("Wyłącz komputer" via shutdown.exe with 60-second grace window)
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from enum import Enum
from typing import Optional

logger = logging.getLogger("yt_downloader.power")


class PowerAction(str, Enum):
    """Supported post-queue power and lifecycle actions."""
    NONE = "none"
    QUIT = "quit"
    SLEEP = "sleep"
    SHUTDOWN = "shutdown"


def execute_power_action(action: PowerAction | str) -> bool:
    """Execute selected post-queue system or application action on Windows."""
    act_str = getattr(action, "value", str(action)).lower().strip()
    if act_str in {PowerAction.NONE.value, "", "null", "none"}:
        return True

    logger.info("Executing post-queue power action: %s", act_str)

    # 1. Quit application
    if act_str == PowerAction.QUIT.value:
        try:
            from backend.app.server import get_active_webview_window
            win = get_active_webview_window()
            if win:
                win.destroy()
            else:
                os._exit(0)
            return True
        except Exception as exc:
            logger.warning("Error during quit power action: %s", exc)
            os._exit(0)

    # 2. OS-level power actions (Windows only)
    if sys.platform != "win32":
        logger.warning("OS power actions (sleep/shutdown) are only supported on Windows.")
        return False

    try:
        if act_str == PowerAction.SLEEP.value:
            # Execute rundll32.exe powrprof.dll,SetSuspendState 0,1,0
            subprocess.Popen(
                ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return True
        elif act_str == PowerAction.SHUTDOWN.value:
            # 60s timed shutdown with cancel possibility
            subprocess.Popen(
                ["shutdown.exe", "/s", "/t", "60", "/c", "Zakończono pobieranie kolejki YouTube Downloader"],
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return True
    except Exception as exc:
        logger.error("Failed executing Windows power action '%s': %s", act_str, exc)
        return False

    return False


def abort_shutdown() -> bool:
    """Abort a pending Windows shutdown initiated by shutdown.exe /s."""
    if sys.platform != "win32":
        return False
    try:
        subprocess.Popen(
            ["shutdown.exe", "/a"],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        logger.info("Executed shutdown abort (shutdown.exe /a)")
        return True
    except Exception as exc:
        logger.warning("Failed aborting shutdown: %s", exc)
        return False

