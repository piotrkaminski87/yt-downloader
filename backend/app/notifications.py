"""Windows Native Toast Notification Integration (Windows 10 & 11).

Delivers native OS toast notifications on download completion with
interactive click-to-open actions in Windows Explorer.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

logger = logging.getLogger("yt_downloader.notifications")


def open_file_in_explorer(file_path: str) -> None:
    """Open Windows Explorer with the downloaded file selected (or open target folder)."""
    if not file_path:
        return
    try:
        norm_path = os.path.normpath(file_path)
        if os.path.exists(norm_path) and os.path.isfile(norm_path):
            subprocess.Popen(f'explorer /select,"{norm_path}"')
        elif os.path.exists(norm_path) and os.path.isdir(norm_path):
            subprocess.Popen(f'explorer "{norm_path}"')
        else:
            parent = os.path.dirname(norm_path)
            if os.path.exists(parent):
                subprocess.Popen(f'explorer "{parent}"')
    except Exception as exc:
        logger.warning("Failed opening explorer for '%s': %s", file_path, exc)


def send_completion_notification(title: str, file_path: str) -> None:
    """Deliver a native Windows toast notification upon download completion."""
    if sys.platform != "win32":
        return

    clean_title = (title or "Plik pobrany").strip()
    if os.path.sep in clean_title or "/" in clean_title:
        clean_title = os.path.basename(clean_title)

    notification_title = "Pobieranie zakończone"

    # 1. Primary: windows-toasts (WinRT interactable toast)
    try:
        from windows_toasts import InteractableWindowsToaster, Toast, ToastButton

        toaster = InteractableWindowsToaster("YouTube Downloader")
        toast = Toast([notification_title, clean_title])
        toast.on_activated = lambda _: open_file_in_explorer(file_path)
        toast.AddAction(ToastButton(content="Pokaż w folderze", arguments=file_path))
        toaster.show_toast(toast)
        logger.info("Delivered native toast notification: %s", clean_title)
        return
    except Exception as wt_err:
        logger.debug("windows-toasts delivery failed (%s), trying PowerShell fallback...", wt_err)

    # 2. Secondary fallback: PowerShell WinRT Toast Notification
    try:
        ps_title = notification_title.replace("'", "''").replace('"', '`"')
        ps_msg = clean_title.replace("'", "''").replace('"', '`"')
        ps_cmd = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
            "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            "$textNodes = $template.GetElementsByTagName('text'); "
            f"$textNodes.Item(0).AppendChild($template.CreateTextNode('{ps_title}')) | Out-Null; "
            f"$textNodes.Item(1).AppendChild($template.CreateTextNode('{ps_msg}')) | Out-Null; "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('YouTube Downloader').Show($toast);"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        logger.info("Delivered PowerShell fallback toast notification: %s", clean_title)
    except Exception as ps_err:
        logger.warning("Failed triggering toast notification fallback: %s", ps_err)

