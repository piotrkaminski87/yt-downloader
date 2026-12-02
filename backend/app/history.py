"""Download History & Duplicate Registry Engine (OWASP ASVS v4.0.3).

Provides a local, thread-safe SQLite-backed registry to track downloaded YouTube videos.
Stores:
- canonical video_id
- source url
- video title
- download format ('video' / 'mp3') and quality
- destination file_path and file_size
- completion timestamp

Allows instant duplicate detection, history search, and verification of local file existence.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.paths import get_history_db_path

logger = logging.getLogger("yt_downloader.history")

# Regular expression to extract standard 11-char canonical YouTube video ID
YOUTUBE_ID_RE = re.compile(
    r"(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/|\/live\/|^)([a-zA-Z0-9_-]{11})(?:[?&/#]|$)"
)


def extract_youtube_video_id(url_or_id: Optional[str]) -> Optional[str]:
    """Extract YouTube 11-char canonical video ID from URL or bare ID string."""
    if not url_or_id:
        return None
    s = url_or_id.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]{11}", s):
        return s
    match = YOUTUBE_ID_RE.search(s)
    if match:
        return match.group(1)
    # Check fallback for query params like ?v=
    query_match = re.search(r"[?&]v=([a-zA-Z0-9_-]{11})", s)
    if query_match:
        return query_match.group(1)
    return None


def compute_file_sha256(file_path: Path | str, chunk_size: int = 65536) -> Optional[str]:
    """Compute cryptographic SHA-256 digest of a local file in bounded chunks.

    Args:
        file_path: Path to target file.
        chunk_size: Read buffer size in bytes (default 64 KB).

    Returns:
        Hexadecimal SHA-256 string, or None if file does not exist or cannot be read.
    """
    p = Path(file_path)
    if not p.is_file():
        return None

    sha256 = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            while chunk := f.read(chunk_size):
                sha256.update(chunk)
        return sha256.hexdigest()
    except OSError as err:
        logger.warning("Could not calculate SHA-256 for file '%s': %s", p, err)
        return None


class DownloadHistoryManager:
    """Thread-safe SQLite database manager for tracking downloaded videos and duplicate detection."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        """Initialize database connection and ensure schema existence."""
        if db_path is None:
            self._db_path = get_history_db_path()
        else:
            self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._init_db()

    @contextlib.contextmanager
    def _get_connection(self):
        """Yield a managed SQLite connection that closes automatically."""
        conn = sqlite3.connect(
            str(self._db_path),
            timeout=15.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_db(self) -> None:
        """Create database tables and indexes if they do not exist."""
        with self._lock:
            with self._get_connection() as conn:
                try:
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA synchronous=NORMAL;")
                except Exception:
                    pass
                # Primary downloads_history table
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS downloads_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        video_id TEXT NOT NULL,
                        url TEXT,
                        title TEXT,
                        format TEXT,
                        quality TEXT,
                        file_path TEXT,
                        file_size INTEGER,
                        downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_downloads_history_video_id ON downloads_history(video_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_downloads_history_downloaded_at ON downloads_history(downloaded_at);"
                )

                # Legacy download_history table for backward compatibility with existing tests
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS download_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        video_id TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        sha256_hash TEXT,
                        title TEXT,
                        timestamp REAL NOT NULL
                    );
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_history_video_id ON download_history(video_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_history_timestamp ON download_history(timestamp);"
                )
                conn.commit()

    def add_record(
        self,
        video_id: str,
        url: Optional[str] = None,
        title: Optional[str] = None,
        format: Optional[str] = None,
        quality: Optional[str] = None,
        file_path: Optional[str] = None,
        file_size: Optional[int] = None,
        downloaded_at: Optional[str] = None,
        download_format: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Insert completed download entry into downloads_history.

        Args:
            video_id: Standard 11-char canonical YouTube video ID.
            url: Original YouTube source URL.
            title: Sanitized title of the video.
            format: Download mode/format ('video' or 'mp3').
            quality: Video resolution or audio bitrate.
            file_path: Local output media file path.
            file_size: File size in bytes.
            downloaded_at: ISO or SQLite timestamp string.

        Returns:
            Dictionary representation of the newly inserted record.
        """
        clean_vid = video_id.strip()
        clean_url = url.strip() if url else f"https://www.youtube.com/watch?v={clean_vid}"
        fmt = format or download_format or "video"
        clean_format = fmt.strip().lower()
        clean_quality = str(quality).strip() if quality else None
        clean_path = str(file_path).strip() if file_path else ""

        calc_size = file_size
        if calc_size is None and clean_path and os.path.isfile(clean_path):
            try:
                calc_size = os.path.getsize(clean_path)
            except OSError:
                calc_size = None

        with self._lock:
            with self._get_connection() as conn:
                if downloaded_at:
                    cursor = conn.execute(
                        """
                        INSERT INTO downloads_history (video_id, url, title, format, quality, file_path, file_size, downloaded_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            clean_vid,
                            clean_url,
                            title,
                            clean_format,
                            clean_quality,
                            clean_path,
                            calc_size,
                            downloaded_at,
                        ),
                    )
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO downloads_history (video_id, url, title, format, quality, file_path, file_size)
                        VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            clean_vid,
                            clean_url,
                            title,
                            clean_format,
                            clean_quality,
                            clean_path,
                            calc_size,
                        ),
                    )
                record_id = cursor.lastrowid

                # Synchronize legacy table for older tests
                conn.execute(
                    """
                    INSERT INTO download_history (video_id, mode, file_path, sha256_hash, title, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (clean_vid, clean_format, clean_path, None, title, time.time()),
                )
                conn.commit()

        logger.info(
            "Registered completed download in history: id=%s, video_id=%s, format=%s, path=%s",
            record_id,
            clean_vid,
            clean_format,
            clean_path,
        )

        return {
            "id": record_id,
            "video_id": clean_vid,
            "url": clean_url,
            "title": title,
            "format": clean_format,
            "quality": clean_quality,
            "file_path": clean_path,
            "file_size": calc_size,
            "downloaded_at": downloaded_at,
            "file_exists": bool(clean_path and os.path.exists(clean_path)),
        }

    def record_download(
        self,
        video_id: str,
        mode: str,
        file_path: str,
        sha256_hash: Optional[str] = None,
        title: Optional[str] = None,
        timestamp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Backward-compatible entry point for existing downloader and unit test calls."""
        clean_vid = video_id.strip()
        clean_mode = mode.strip().lower()
        clean_path = str(file_path).strip()
        ts = timestamp if timestamp is not None else time.time()
        dt_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))

        res = self.add_record(
            video_id=clean_vid,
            title=title,
            format=clean_mode,
            file_path=clean_path,
            downloaded_at=dt_str,
        )

        final_hash = sha256_hash
        if not final_hash and clean_path:
            final_hash = compute_file_sha256(clean_path)

        if final_hash:
            with self._lock:
                with self._get_connection() as conn:
                    conn.execute(
                        "UPDATE download_history SET sha256_hash = ? WHERE video_id = ? AND timestamp >= ?;",
                        (final_hash, clean_vid, ts - 5.0),
                    )
                    conn.commit()

        res["mode"] = clean_mode
        res["sha256_hash"] = final_hash
        res["timestamp"] = ts
        return res

    def check_duplicate(self, url_or_id: str) -> Dict[str, Any]:
        """Check if YouTube 11-char video ID was previously downloaded and return file existence status.

        Args:
            url_or_id: YouTube video URL or 11-character video ID.

        Returns:
            Dictionary with is_duplicate, video_id, and existing record with live file_exists boolean.
        """
        vid = extract_youtube_video_id(url_or_id)
        if not vid:
            return {"is_duplicate": False, "video_id": None, "existing": None}

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, video_id, url, title, format, quality, file_path, file_size, downloaded_at
                    FROM downloads_history
                    WHERE video_id = ?
                    ORDER BY downloaded_at DESC, id DESC
                    LIMIT 1;
                    """,
                    (vid,),
                )
                row = cursor.fetchone()
                if row:
                    rec = dict(row)
                    fp = rec.get("file_path")
                    rec["file_exists"] = bool(fp and os.path.exists(fp))
                    if not rec.get("file_size") and rec["file_exists"] and os.path.isfile(fp):
                        try:
                            rec["file_size"] = os.path.getsize(fp)
                        except OSError:
                            pass
                    return {"is_duplicate": True, "video_id": vid, "existing": rec}

                # Fallback to legacy download_history table
                cursor2 = conn.execute(
                    """
                    SELECT id, video_id, file_path, sha256_hash, title, mode, timestamp
                    FROM download_history
                    WHERE video_id = ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT 1;
                    """,
                    (vid,),
                )
                row2 = cursor2.fetchone()
                if row2:
                    fp = row2["file_path"]
                    exists = bool(fp and os.path.exists(fp))
                    f_size = os.path.getsize(fp) if exists and os.path.isfile(fp) else None
                    dt_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row2["timestamp"]))
                    existing = {
                        "id": row2["id"],
                        "video_id": row2["video_id"],
                        "url": f"https://www.youtube.com/watch?v={row2['video_id']}",
                        "title": row2["title"],
                        "format": row2["mode"],
                        "quality": None,
                        "file_path": fp,
                        "file_size": f_size,
                        "downloaded_at": dt_str,
                        "file_exists": exists,
                    }
                    return {"is_duplicate": True, "video_id": vid, "existing": existing}

        return {"is_duplicate": False, "video_id": vid, "existing": None}

    def list_history(self, search: str = "", limit: int = 100) -> List[Dict[str, Any]]:
        """Query records ordered by downloaded_at DESC with live file_exists check.

        Args:
            search: Optional substring filter matching title, url, or video_id.
            limit: Maximum number of records to return (default 100, capped at 500).

        Returns:
            List of record dictionaries.
        """
        bounded_limit = min(500, max(1, limit))
        search_term = f"%{search.strip()}%" if search and search.strip() else None

        with self._lock:
            with self._get_connection() as conn:
                if search_term:
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, url, title, format, quality, file_path, file_size, downloaded_at
                        FROM downloads_history
                        WHERE title LIKE ? OR url LIKE ? OR video_id LIKE ?
                        ORDER BY downloaded_at DESC, id DESC
                        LIMIT ?;
                        """,
                        (search_term, search_term, search_term, bounded_limit),
                    )
                else:
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, url, title, format, quality, file_path, file_size, downloaded_at
                        FROM downloads_history
                        ORDER BY downloaded_at DESC, id DESC
                        LIMIT ?;
                        """,
                        (bounded_limit,),
                    )
                rows = cursor.fetchall()
                results = []
                for r in rows:
                    item = dict(r)
                    fp = item.get("file_path")
                    item["file_exists"] = bool(fp and os.path.exists(fp))
                    if not item.get("file_size") and item["file_exists"] and os.path.isfile(fp):
                        try:
                            item["file_size"] = os.path.getsize(fp)
                        except OSError:
                            pass
                    results.append(item)
                return results

    def is_downloaded(self, video_id: str, mode: Optional[str] = None) -> bool:
        """Check if video_id has already been recorded in history."""
        clean_vid = video_id.strip()
        with self._lock:
            with self._get_connection() as conn:
                if mode:
                    clean_mode = mode.strip().lower()
                    cursor = conn.execute(
                        "SELECT 1 FROM downloads_history WHERE video_id = ? AND format = ? LIMIT 1;",
                        (clean_vid, clean_mode),
                    )
                else:
                    cursor = conn.execute(
                        "SELECT 1 FROM downloads_history WHERE video_id = ? LIMIT 1;",
                        (clean_vid,),
                    )
                if cursor.fetchone() is not None:
                    return True

                # Fallback to download_history
                if mode:
                    cursor2 = conn.execute(
                        "SELECT 1 FROM download_history WHERE video_id = ? AND mode = ? LIMIT 1;",
                        (clean_vid, clean_mode),
                    )
                else:
                    cursor2 = conn.execute(
                        "SELECT 1 FROM download_history WHERE video_id = ? LIMIT 1;",
                        (clean_vid,),
                    )
                return cursor2.fetchone() is not None

    def get_record(self, video_id: str, mode: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Retrieve most recent record for a video ID."""
        clean_vid = video_id.strip()
        with self._lock:
            with self._get_connection() as conn:
                if mode:
                    clean_mode = mode.strip().lower()
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                        FROM download_history
                        WHERE video_id = ? AND mode = ?
                        ORDER BY timestamp DESC
                        LIMIT 1;
                        """,
                        (clean_vid, clean_mode),
                    )
                else:
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                        FROM download_history
                        WHERE video_id = ?
                        ORDER BY timestamp DESC
                        LIMIT 1;
                        """,
                        (clean_vid,),
                    )
                row = cursor.fetchone()
                if row:
                    return dict(row)
                return None

    def get_history(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """Query historical download records ordered chronologically descending (legacy)."""
        bounded_limit = min(500, max(1, limit))
        bounded_offset = max(0, offset)

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                    FROM download_history
                    ORDER BY timestamp DESC
                    LIMIT ? OFFSET ?;
                    """,
                    (bounded_limit, bounded_offset),
                )
                return [dict(row) for row in cursor.fetchall()]

    def delete_record(self, record_id_or_video_id: int | str) -> bool:
        """Delete a single history record by primary key id or 11-char video ID."""
        with self._lock:
            with self._get_connection() as conn:
                deleted = False
                if isinstance(record_id_or_video_id, int) or (
                    isinstance(record_id_or_video_id, str) and record_id_or_video_id.isdigit()
                ):
                    rec_id = int(record_id_or_video_id)
                    c1 = conn.execute("DELETE FROM downloads_history WHERE id = ?;", (rec_id,))
                    c2 = conn.execute("DELETE FROM download_history WHERE id = ?;", (rec_id,))
                    deleted = c1.rowcount > 0 or c2.rowcount > 0
                else:
                    vid = str(record_id_or_video_id).strip()
                    c1 = conn.execute("DELETE FROM downloads_history WHERE video_id = ?;", (vid,))
                    c2 = conn.execute("DELETE FROM download_history WHERE video_id = ?;", (vid,))
                    deleted = c1.rowcount > 0 or c2.rowcount > 0
                conn.commit()
                return deleted

    def clear_history(self) -> None:
        """Purge all download history records without deleting physical media files."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM downloads_history;")
                conn.execute("DELETE FROM download_history;")
                conn.commit()
        logger.info("Purged all entries from download history database.")

    def backup_and_encrypt(self, enc_path: Optional[Path | str] = None) -> Path:
        """Safely snapshot SQLite database and encrypt with AES-256-GCM (OWASP ASVS Level 2)."""
        from backend.app.crypto_store import crypto_store

        with self._lock:
            return crypto_store.backup_and_encrypt_database(self._db_path, enc_path)

    def restore_from_encrypted(self, enc_path: Path | str) -> None:
        """Verify AES-256-GCM integrity tag and restore SQLite database from backup."""
        from backend.app.crypto_store import crypto_store

        with self._lock:
            crypto_store.restore_encrypted_database(enc_path, self._db_path)


# Singleton registry instance for desktop backend
history_manager = DownloadHistoryManager()
