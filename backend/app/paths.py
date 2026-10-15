"""Universal Resource & Path Resolver for Development & PyInstaller Frozen Bundles."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger("yt_downloader.paths")


def get_bundle_dir() -> Path:
    """Return root directory for application assets, handling PyInstaller sys._MEIPASS."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    # In dev mode: project root is 3 levels up from backend/app/paths.py
    return Path(__file__).resolve().parent.parent.parent


def is_frozen() -> bool:
    """Check if the application is running in a PyInstaller frozen bundle."""
    return getattr(sys, "frozen", False)


def get_ffmpeg_dir() -> str:
    """Resolve directory containing FFmpeg and FFprobe binaries for yt-dlp.

    Handles PyInstaller frozen mode (sys._MEIPASS), local project bin/,
    system PATH, and imageio-ffmpeg auto-fallback.

    Returns:
        Absolute string path to directory containing ffmpeg and ffprobe binaries.
    """
    bundle_dir = get_bundle_dir()
    exe_suffix = ".exe" if os.name == "nt" else ""
    ffmpeg_name = f"ffmpeg{exe_suffix}"
    ffprobe_name = f"ffprobe{exe_suffix}"

    # 1. PyInstaller Frozen Bundle check
    if is_frozen():
        frozen_candidates = [
            bundle_dir / "bin",
            bundle_dir,
        ]
        for candidate in frozen_candidates:
            if (candidate / ffmpeg_name).is_file():
                return str(candidate.resolve())

    # 2. Local project bin/ directory check
    local_bin = bundle_dir / "bin"
    if (local_bin / ffmpeg_name).is_file():
        # Ensure ffprobe exists alongside ffmpeg
        target_ffprobe = local_bin / ffprobe_name
        if not target_ffprobe.is_file():
            try:
                shutil.copyfile(local_bin / ffmpeg_name, target_ffprobe)
            except Exception as copy_err:
                logger.debug("Failed duplicating ffprobe fallback in bin/: %s", copy_err)
        return str(local_bin.resolve())

    # 3. System PATH check
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        sys_path = Path(sys_ffmpeg).resolve()
        if sys_path.is_file():
            return str(sys_path.parent)

    # 4. imageio-ffmpeg auto-fallback
    try:
        import imageio_ffmpeg

        pkg_ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        if pkg_ffmpeg and Path(pkg_ffmpeg).is_file():
            try:
                local_bin.mkdir(parents=True, exist_ok=True)
                target_ffmpeg = local_bin / ffmpeg_name
                if not target_ffmpeg.exists():
                    shutil.copyfile(pkg_ffmpeg, target_ffmpeg)
                    logger.info("Copied imageio-ffmpeg to %s", target_ffmpeg)

                target_ffprobe = local_bin / ffprobe_name
                if not target_ffprobe.exists():
                    sys_ffprobe = shutil.which("ffprobe")
                    if sys_ffprobe and Path(sys_ffprobe).is_file():
                        shutil.copyfile(sys_ffprobe, target_ffprobe)
                    else:
                        shutil.copyfile(pkg_ffmpeg, target_ffprobe)

                return str(local_bin.resolve())
            except Exception as copy_err:
                logger.debug("Failed populating bin/ from imageio-ffmpeg: %s", copy_err)
            return str(Path(pkg_ffmpeg).resolve().parent)
    except Exception as img_err:
        logger.debug("imageio-ffmpeg fallback unavailable: %s", img_err)

    return str(local_bin.resolve())
